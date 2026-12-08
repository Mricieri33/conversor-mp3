"""Regras de acesso: senhas, sessões, bloqueio por erros e rede de casa."""

import base64
import binascii
import hashlib
import hmac
import ipaddress
import math
import secrets
import time
from pathlib import Path

MAX_FAILURES = 8
LOCK_SECONDS = 15 * 60


Users = tuple[tuple[str, str], ...]


def check_credentials(username: str, password: str, users: Users) -> str | None:
    """Return the name of the login that matches, if any."""
    found = None
    # Check every login, so the time spent does not reveal which name exists.
    for name, expected in users:
        if hmac.compare_digest(username.encode(), name.encode()) & hmac.compare_digest(password.encode(), expected.encode()):
            found = name
    return found


class Sessions:
    """Signed login cookies.

    The cookie holds the name, the expiry and a random value, never the password.
    The signature also covers the password, so changing it ends the old sessions.
    """

    def __init__(self, secret: bytes, lifetime_seconds: int, clock=time.time) -> None:
        self.secret = secret
        self.lifetime_seconds = lifetime_seconds
        self._clock = clock
        # Logged out tokens and when they would have expired anyway.
        self._revoked: dict[str, float] = {}

    def create(self, name: str, password: str) -> str:
        encoded = base64.urlsafe_b64encode(name.encode()).decode()
        payload = f"{encoded}.{int(self._clock()) + self.lifetime_seconds}.{secrets.token_urlsafe(12)}"
        return f"{payload}.{self._sign(payload, password)}"

    def read(self, token: str, users: Users) -> str | None:
        """Return the logged in name, or None if the token is not valid now."""
        try:
            payload, signature = token.rsplit(".", 1)
            encoded, expires, _ = payload.split(".")
            name = base64.urlsafe_b64decode(encoded.encode()).decode()
            if int(expires) <= self._clock() or token in self._revoked:
                return None
        except (ValueError, binascii.Error):
            return None
        for user, password in users:
            if user == name and hmac.compare_digest(signature.encode(), self._sign(payload, password).encode()):
                return user
        return None

    def revoke(self, token: str) -> None:
        now = self._clock()
        self._revoked = {t: until for t, until in self._revoked.items() if until > now}
        self._revoked[token] = now + self.lifetime_seconds

    def _sign(self, payload: str, password: str) -> str:
        return hmac.new(self.secret, f"{payload}\0{password}".encode(), hashlib.sha256).hexdigest()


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
