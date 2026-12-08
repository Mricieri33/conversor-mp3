"""Configurações via variáveis de ambiente."""

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _positive_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit() or int(raw) <= 0:
        raise RuntimeError(f"{name} must be a positive integer, got {raw!r}")
    return int(raw)


@dataclass(frozen=True)
class Settings:
    users: tuple[tuple[str, str], ...]
    auth_disabled: bool
    max_duration_minutes: int
    file_ttl_minutes: int
    rate_limit_per_client: int
    rate_limit_per_hour: int
    on_render: bool
    trust_proxy: bool
    home_only_user: str
    home_networks_file: Path
    session_secret: bytes
    session_days: int
    cookie_secure: bool
    tmp_dir: Path


def _auth_disabled() -> bool:
    # The login is on unless it is turned off on purpose.
    return os.getenv("AUTH_DISABLED", "").strip().lower() == "true"


def _users() -> tuple[tuple[str, str], ...]:
    """APP_USERNAME/APP_PASSWORD, plus optional logins with suffixes _2 to _9."""
    users = []
    for suffix in ("", *(f"_{number}" for number in range(2, 10))):
        name = os.getenv(f"APP_USERNAME{suffix}", "")
        password = os.getenv(f"APP_PASSWORD{suffix}", "")
        if bool(name) != bool(password):
            raise RuntimeError(f"APP_USERNAME{suffix} and APP_PASSWORD{suffix} must be set together")
        if name:
            users.append((name, password))
    if len({name for name, _ in users}) != len(users):
        raise RuntimeError("Each login needs a different user name")
    return tuple(users)


def _session_secret() -> bytes:
    """The key that signs the login cookies. Without it, a restart logs everyone out."""
    value = os.getenv("SESSION_SECRET", "").strip()
    if not value:
        return secrets.token_bytes(32)
    if len(value) < 32:
        raise RuntimeError("SESSION_SECRET must have at least 32 characters")
    return value.encode()


def load_settings() -> Settings:
    return Settings(
        users=_users(),
        auth_disabled=_auth_disabled(),
        max_duration_minutes=_positive_int("MAX_DURATION_MINUTES", 10),
        file_ttl_minutes=_positive_int("FILE_TTL_MINUTES", 10),
        rate_limit_per_client=_positive_int("RATE_LIMIT_PER_CLIENT", 5),
        rate_limit_per_hour=_positive_int("RATE_LIMIT_PER_HOUR", 30),
        on_render=bool(os.getenv("RENDER")),
        trust_proxy=os.getenv("TRUST_PROXY", "").strip().lower() == "true",
        tmp_dir=BASE_DIR / "tmp",
        session_secret=_session_secret(),
        session_days=_positive_int("SESSION_DAYS", 30),
        # The cookie only travels over HTTPS (localhost counts as safe).
        cookie_secure=os.getenv("COOKIE_SECURE", "").strip().lower() != "false",
        home_only_user=os.getenv("HOME_ONLY_USER", "").strip(),
        home_networks_file=Path(os.getenv("HOME_NETWORKS_FILE", "/tmp/home-networks")),
    )
