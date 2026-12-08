"""Regras de acesso: bloqueio após senhas erradas e restrição na rede de casa."""

import ipaddress
import math
import time
from pathlib import Path

MAX_FAILURES = 8
LOCK_SECONDS = 15 * 60


def is_home(address: str, networks_file: Path) -> bool:
    """Is this visitor on the home network?

    A private address is this computer or its own network. The public addresses of
    the home connection come from a file, because the provider may change them.
    """
    try:
        visitor = ipaddress.ip_address(address)
    except ValueError:
        return False
    if visitor.is_private or visitor.is_loopback:
        return True
    try:
        lines = networks_file.read_text().split()
    except OSError:
        return False
    for line in lines:
        try:
            if visitor in ipaddress.ip_network(line, strict=False):
                return True
        except ValueError:
            continue
    return False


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
