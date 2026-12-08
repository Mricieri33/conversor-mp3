"""Controle de tarefas: status, fila e limpeza.

Everything lives in memory: after a restart, old job ids are simply unknown.
"""

import logging
import re
import shutil
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path

from app.converter import FORMATS, ConversionError, ProviderBlocked, Result, convert, validate_url

log = logging.getLogger("uvicorn.error")

_JOB_DIR = re.compile(r"[0-9a-f]{32}")
CLEANUP_INTERVAL_SECONDS = 30
# Waits before each new attempt when the provider blocks us: 3 retries at most.
RETRY_DELAYS_SECONDS = (5, 10, 20)


class QueueFull(ConversionError):
    message = "Fila cheia. Espere uma conversão terminar."


class TooManyRequests(ConversionError):
    message = "Muitos pedidos. Aguarde alguns minutos e tente novamente."


# Limits that protect the site from being flooded. A "client" is a login or an address.
CLIENT_WINDOW_SECONDS = 600
MAX_ACTIVE_PER_CLIENT = 2


@dataclass
class Job:
    id: str
    url: str
    audio_format: str = "m4a"
    client: str = ""
    state: str = "queued"  # queued, running, done or failed
    stage: str = "analisando o vídeo"
    percent: float | None = None
    error: str = ""
    result: Result | None = None
    started_at: float | None = None
    finished_at: float | None = None


class JobManager:
    """Runs one conversion at a time in a background thread."""

    def __init__(
        self,
        tmp_dir: Path,
        max_duration_minutes: int,
        ttl_minutes: int,
        max_queued: int = 10,
        max_per_client: int = 5,
        max_per_hour: int = 30,
    ) -> None:
        self.max_per_client = max_per_client
        self.max_per_hour = max_per_hour
        # (time, client) of each request accepted in the last hour.
        self._recent: deque[tuple[float, str]] = deque()
        self.tmp_dir = tmp_dir
        self.max_duration_minutes = max_duration_minutes
        self.ttl_seconds = ttl_minutes * 60
        self.max_queued = max_queued
        self._jobs: dict[str, Job] = {}
        self._queue: deque[str] = deque()
        self._changed = threading.Condition()
        self._stopped = threading.Event()

    def start(self) -> None:
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        # Files left by a previous run can never be downloaded again.
        for path in self._job_dirs():
            shutil.rmtree(path, ignore_errors=True)
        for target in (self._work, self._clean_periodically):
            threading.Thread(target=target, daemon=True).start()

    def stop(self) -> None:
        self._stopped.set()
        with self._changed:
            self._changed.notify_all()

    def _check_limits(self, client: str, now: float) -> None:
        """Must be called while holding the lock."""
        while self._recent and now - self._recent[0][0] >= 3600:
            self._recent.popleft()
        by_client = sum(1 for at, who in self._recent if who == client and now - at < CLIENT_WINDOW_SECONDS)
        active = sum(1 for j in self._jobs.values() if j.client == client and j.state in ("queued", "running"))
        if active >= MAX_ACTIVE_PER_CLIENT:
            raise TooManyRequests("Você já tem duas conversões em andamento. Espere uma terminar.")
        if by_client >= self.max_per_client or len(self._recent) >= self.max_per_hour:
            raise TooManyRequests()

    def submit(self, url: str, audio_format: str = "m4a", client: str = "") -> Job:
        url = validate_url(url)
        if audio_format not in FORMATS:
            raise ConversionError("Formato inválido.")
        with self._changed:
            if len(self._queue) >= self.max_queued:
                raise QueueFull()
            now = time.time()
            self._check_limits(client, now)
            self._recent.append((now, client))
            job = Job(id=uuid.uuid4().hex, url=url, audio_format=audio_format, client=client)
            self._jobs[job.id] = job
            self._queue.append(job.id)
            self._changed.notify_all()
            log.info("job accepted from %s", client or "unknown")
            return replace(job)

    def get(self, job_id: str) -> tuple[Job | None, int]:
        """Return a copy of the job and its place in the queue (0 if not waiting)."""
        with self._changed:
            job = self._jobs.get(job_id)
            if job is None:
                return None, 0
            position = self._queue.index(job_id) + 1 if job_id in self._queue else 0
            return replace(job), position

    def remove(self, job_id: str) -> None:
        """Forget a finished job and delete its files."""
        if not _JOB_DIR.fullmatch(job_id):
            return
        with self._changed:
            self._jobs.pop(job_id, None)
        shutil.rmtree(self.tmp_dir / job_id, ignore_errors=True)

    def cleanup(self, now: float | None = None) -> None:
        """Delete jobs finished long ago and any folder that no job owns."""
        now = time.time() if now is None else now
        with self._changed:
            expired = [j.id for j in self._jobs.values() if j.finished_at and now - j.finished_at >= self.ttl_seconds]
        for job_id in expired:
            self.remove(job_id)
        for path in self._job_dirs():
            with self._changed:
                owned = path.name in self._jobs
            if not owned:
                shutil.rmtree(path, ignore_errors=True)

    def _job_dirs(self) -> list[Path]:
        return [p for p in self.tmp_dir.iterdir() if p.is_dir() and _JOB_DIR.fullmatch(p.name)]

    def _clean_periodically(self) -> None:
        while not self._stopped.wait(CLEANUP_INTERVAL_SECONDS):
            try:
                self.cleanup()
            except OSError:
                log.exception("cleanup failed")

    def _work(self) -> None:
        while True:
            with self._changed:
                while not self._queue and not self._stopped.is_set():
                    self._changed.wait()
                if self._stopped.is_set():
                    return
                job = self._jobs[self._queue.popleft()]
                job.state = "running"
                job.started_at = time.time()
            self._run(job)

    def _convert_with_retries(self, job: Job, on_progress) -> Result:
        """Try again only after a provider block, which is often temporary."""
        for attempt, delay in enumerate((*RETRY_DELAYS_SECONDS, None), start=1):
            try:
                return convert(
                    job.url, self.tmp_dir / job.id, self.max_duration_minutes, on_progress, job.audio_format
                )
            except ProviderBlocked:
                if delay is None:
                    raise
                log.warning("provider block, retry %d of %d in %d s", attempt, len(RETRY_DELAYS_SECONDS), delay)
                on_progress(f"provedor bloqueou, nova tentativa {attempt} de {len(RETRY_DELAYS_SECONDS)}", None)
                if self._stopped.wait(delay):
                    raise
                on_progress(f"tentativa {attempt + 1}: analisando o vídeo", None)

    def _run(self, job: Job) -> None:
        def on_progress(stage: str, percent: float | None) -> None:
            with self._changed:
                job.stage, job.percent = stage, percent

        result, error = None, ""
        try:
            result = self._convert_with_retries(job, on_progress)
        except ConversionError as exc:
            error = str(exc)
        except Exception:
            log.exception("unexpected conversion failure")
            error = ConversionError.message
        with self._changed:
            job.result, job.error = result, error
            job.state = "done" if result else "failed"
            job.finished_at = time.time()
