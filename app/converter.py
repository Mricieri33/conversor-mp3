"""Lógica do yt-dlp, sem código web.

Teste pelo terminal: python -m app.converter URL [m4a|mp3]
"""

import re
import shutil
import sys
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

# Called with a stage ("baixando" or "convertendo") and a percentage, if known.
ProgressCallback = Callable[[str, float | None], None]


class ConversionError(Exception):
    """Base error. The message is safe to show to the user."""

    message = "Não foi possível converter este vídeo. Tente novamente."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)


class InvalidURL(ConversionError):
    message = "URL inválida. Cole o endereço de um único vídeo."


class VideoUnavailable(ConversionError):
    message = "Vídeo indisponível: privado, removido ou restrito."


class VideoTooLong(ConversionError):
    message = "Vídeo longo demais."


class ProviderBlocked(ConversionError):
    message = "O provedor bloqueou o acesso. Recarregue a página e tente novamente."


# "m4a" keeps the original AAC audio (fast); "mp3" re-encodes at 320 kbps (slow).
FORMATS = ("m4a", "mp3")


def _format_options(audio_format: str) -> tuple[str, dict, dict]:
    """Return the source selector, the extract step and the extra FFmpeg arguments."""
    if audio_format == "mp3":
        extract = {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "320"}
        # LAME effort level 7: noticeably faster on a weak CPU, same bitrate.
        return "bestaudio/best", extract, {"extractaudio": ["-compression_level", "7"]}
    extract = {"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}
    return "bestaudio[ext=m4a]/bestaudio/best", extract, {}


@dataclass(frozen=True)
class Result:
    path: Path
    filename: str
    title: str


# Order matters: the first group that matches wins.
_ERROR_PATTERNS: tuple[tuple[type[ConversionError], tuple[str, ...]], ...] = (
    (ProviderBlocked, ("not a bot", "http error 429", "http error 403", "too many requests")),
    (InvalidURL, ("unsupported url", "is not a valid url", "no suitable extractor")),
    (
        VideoUnavailable,
        (
            "video unavailable",
            "video is unavailable",
            "private video",
            "has been removed",
            "not available",
            "confirm your age",
            "members-only",
            "http error 404",
        ),
    ),
)


def _translate(error: Exception) -> ConversionError:
    text = str(error).lower()
    for error_class, patterns in _ERROR_PATTERNS:
        if any(pattern in text for pattern in patterns):
            return error_class()
    return ConversionError()


def validate_url(url: str) -> str:
    url = url.strip()
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise InvalidURL() from None
    if len(url) > 2000 or parts.scheme not in ("http", "https") or not host or "." not in host:
        raise InvalidURL()
    return url


def sanitize_filename(title: str, max_bytes: int = 180) -> str:
    """Return a name that is valid on Windows, Android and iOS, without extension."""
    name = unicodedata.normalize("NFC", title)
    name = re.sub(r'[<>:"/\\|?*]', " ", name)
    name = "".join(c for c in name if unicodedata.category(c) not in ("Cc", "Cs", "Cn"))
    name = " ".join(name.split()).strip(" .")
    # File systems limit names by bytes, not by characters.
    name = name.encode()[:max_bytes].decode(errors="ignore").rstrip(" .")
    return name or "audio"


def song_name(title: str, artists: list[str] | None = None) -> str:
    """Return "artist - song": the title up to the first parenthesis."""
    name = title.split("(", 1)[0].strip(" -|") or title
    artist = artists[0] if artists else ""
    # Add the artist only when the title does not already carry one.
    if artist and " - " not in name and artist.lower() not in name.lower():
        name = f"{artist} - {name}"
    return name


def convert(
    url: str,
    work_dir: Path,
    max_duration_minutes: int,
    on_progress: ProgressCallback | None = None,
    audio_format: str = "m4a",
) -> Result:
    """Download one video and save its audio, as M4A or MP3, inside work_dir.

    work_dir must not exist yet. It is removed if the conversion fails.
    """
    url = validate_url(url)
    if audio_format not in FORMATS:
        raise ConversionError("Formato inválido.")
    selector, extract, extra_args = _format_options(audio_format)
    notify = on_progress or (lambda stage, percent: None)
    rejection: list[ConversionError] = []

    def check_duration(info: dict, *, incomplete: bool = False) -> str | None:
        if incomplete:
            return None
        duration = info.get("duration")
        if info.get("is_live") or not duration:
            rejection.append(VideoUnavailable("Transmissões ao vivo ou sem duração não são aceitas."))
        elif duration > max_duration_minutes * 60:
            rejection.append(VideoTooLong(f"Vídeo longo demais. Limite: {max_duration_minutes} min."))
        else:
            return None
        return str(rejection[-1])

    def on_download(data: dict) -> None:
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        done = data.get("downloaded_bytes")
        notify("baixando", min(100.0, done * 100 / total) if total and done is not None else None)

    def on_postprocess(data: dict) -> None:
        if data.get("status") == "started" and data.get("postprocessor") == "ExtractAudio":
            notify("convertendo", None)

    options = {
        "format": selector,
        "postprocessor_args": extra_args,
        "outtmpl": str(work_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        # A URL that is only a playlist is listed, never downloaded, then rejected.
        "extract_flat": "in_playlist",
        "playlist_items": "1",
        # No generic extractor: the server must not fetch arbitrary addresses.
        "allowed_extractors": ["default", "-generic"],
        "match_filter": check_duration,
        "writethumbnail": True,
        "postprocessors": [
            {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
            extract,
            {"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": False},
            {"key": "EmbedThumbnail"},
        ],
        "progress_hooks": [on_download],
        "postprocessor_hooks": [on_postprocess],
        "socket_timeout": 30,
        "retries": 3,
        "quiet": True,
        "noprogress": True,
    }

    work_dir.mkdir(parents=True, exist_ok=False)
    try:
        try:
            with YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
        except DownloadError as error:
            raise _translate(error) from error

        if rejection:
            raise rejection[0]
        if not info or info.get("_type") in ("playlist", "multi_video"):
            raise InvalidURL()

        path = work_dir / f"{info['id']}.{audio_format}"
        if not path.is_file():
            raise ConversionError()
        title = info.get("title") or "audio"
        filename = f"{sanitize_filename(song_name(title, info.get('artists')))}.{audio_format}"
        path = path.rename(work_dir / filename)
        return Result(path=path, filename=filename, title=title)
    except BaseException:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise


def main() -> int:
    from app.config import load_settings

    if len(sys.argv) not in (2, 3):
        print("uso: python -m app.converter URL [m4a|mp3]", file=sys.stderr)
        return 2
    settings = load_settings()
    last_stage = [""]

    def show(stage: str, percent: float | None) -> None:
        if stage != last_stage[0]:
            last_stage[0] = stage
            print(f"{stage}...", flush=True)

    try:
        result = convert(sys.argv[1], settings.tmp_dir / uuid.uuid4().hex, settings.max_duration_minutes, show, *sys.argv[2:])
    except ConversionError as error:
        print(f"erro ({type(error).__name__}): {error}", file=sys.stderr)
        return 1
    print(f"arquivo: {result.path}\nnome para download: {result.filename}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
