"""Application settings.

All configuration is read from environment variables only; no secret is ever
hard-coded or written to a file. See ``.env.example`` for the supported keys.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    pool_size: int
    max_overflow: int
    member_auth_secret: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.getenv(
                "DATABASE_URL",
                "postgresql+psycopg://postgres@127.0.0.1:5432/clawhunt",
            ),
            pool_size=int(os.getenv("DB_POOL_SIZE", "10")),
            max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "10")),
            member_auth_secret=os.getenv("MEMBER_AUTH_SECRET", ""),
        )


settings = Settings.from_env()
