"""Runtime configuration, read from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _default_db_path() -> str:
    explicit = os.getenv("DB_PATH")
    if explicit:
        return explicit
    # Railway exposes the mount path of an attached volume here.
    volume = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
    if volume:
        return os.path.join(volume, "stickerlock.db")
    return os.path.join("data", "stickerlock.db")


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: str
    # Spec default: the lock applies to everyone, so admins are NOT exempt
    # unless you explicitly relax it. See ENFORCE_ON_ADMINS below.
    exempt_admins: bool
    allow_all_when_empty: bool
    log_level: str
    on_railway_without_volume: bool

    @classmethod
    def from_env(cls) -> "Config":
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise RuntimeError("BOT_TOKEN environment variable is required.")
        on_railway = bool(os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_PROJECT_ID"))
        has_volume = bool(os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or os.getenv("DB_PATH"))
        return cls(
            bot_token=token,
            db_path=_default_db_path(),
            # ENFORCE_ON_ADMINS=true -> admins are checked too (exempt_admins=False)
            exempt_admins=not _flag("ENFORCE_ON_ADMINS", default=False),
            allow_all_when_empty=_flag("ALLOW_ALL_WHEN_EMPTY", default=False),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            on_railway_without_volume=on_railway and not has_volume,
        )
