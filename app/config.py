"""Configurações via variáveis de ambiente."""

import os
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
    username: str
    password: str
    auth_disabled: bool
    max_duration_minutes: int
    file_ttl_minutes: int
    tmp_dir: Path


def _auth_disabled() -> bool:
    # Render always sets RENDER=true: the public site can never run without login.
    if os.getenv("RENDER"):
        return False
    return os.getenv("AUTH_DISABLED", "").strip().lower() == "true"


def load_settings() -> Settings:
    return Settings(
        username=os.getenv("APP_USERNAME", ""),
        password=os.getenv("APP_PASSWORD", ""),
        auth_disabled=_auth_disabled(),
        max_duration_minutes=_positive_int("MAX_DURATION_MINUTES", 10),
        file_ttl_minutes=_positive_int("FILE_TTL_MINUTES", 10),
        tmp_dir=BASE_DIR / "tmp",
    )
