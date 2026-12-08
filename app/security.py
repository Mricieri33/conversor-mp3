"""Trava o login após muitas senhas erradas. Fica na memória do processo."""

import math
import time

MAX_FAILURES = 8
LOCK_SECONDS = 15 * 60


class LoginGuard:
    """Counts wrong passwords per address and locks the address for a while."""

    def __init__(self, max_failures: int = MAX_FAILURES, lock_seconds: int = LOCK_SECONDS, clock=time.monotonic) -> None:
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self._clock = clock
        self._failures: dict[str, list[float]] = {}
        self._locked_until: dict[str, float] = {}

    def seconds_locked(self, address: str) -> int:
        remaining = self._locked_until.get(address, 0) - self._clock()
        if remaining > 0:
            return math.ceil(remaining)
        self._locked_until.pop(address, None)
        return 0

    def failed(self, address: str) -> bool:
        """Register a wrong password. Return True if the address is now locked."""
        now = self._clock()
        self._forget_old(now)
        recent = self._failures.setdefault(address, [])
        recent.append(now)
        if len(recent) < self.max_failures:
            return False
        del self._failures[address]
        self._locked_until[address] = now + self.lock_seconds
        return True

    def _forget_old(self, now: float) -> None:
        for address, times in list(self._failures.items()):
            times[:] = [t for t in times if now - t < self.lock_seconds]
            if not times:
                del self._failures[address]
