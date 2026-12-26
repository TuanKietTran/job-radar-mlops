"""Settings loaded from the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass

from .db import DEFAULT_DB


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "y", "on")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


@dataclass
class Settings:
    radar_db: str = DEFAULT_DB
    radar_workers: int = os.cpu_count() or 1
    llm_provider: str = "model"
    llm_allow_fallback: bool = False
    model_base_url: str | None = None
    model_api_key: str | None = None
    model_name: str = "model"
    model_timeout_seconds: int = 120
    radar_allow_real_submissions: bool = False
    radar_fixture_mode: bool = True

    @property
    def db_path(self) -> str:
        return self.radar_db

    @property
    def workers(self) -> int:
        return self.radar_workers

    @property
    def RADAR_DB(self) -> str:
        return self.radar_db

    @property
    def RADAR_WORKERS(self) -> int:
        return self.radar_workers

    @property
    def LLM_PROVIDER(self) -> str:
        return self.llm_provider

    @property
    def LLM_ALLOW_FALLBACK(self) -> bool:
        return self.llm_allow_fallback

    @property
    def MODEL_BASE_URL(self) -> str | None:
        return self.model_base_url

    @property
    def MODEL_API_KEY(self) -> str | None:
        return self.model_api_key

    @property
    def MODEL_NAME(self) -> str:
        return self.model_name

    @property
    def MODEL_TIMEOUT_SECONDS(self) -> int:
        return self.model_timeout_seconds

    @property
    def RADAR_ALLOW_REAL_SUBMISSIONS(self) -> bool:
        return self.radar_allow_real_submissions

    @property
    def RADAR_FIXTURE_MODE(self) -> bool:
        return self.radar_fixture_mode


def load_settings() -> Settings:
    """Load Settings from the environment, applying documented defaults."""
    return Settings(
        radar_db=os.environ.get("RADAR_DB") or DEFAULT_DB,
        radar_workers=_env_int("RADAR_WORKERS", os.cpu_count() or 1),
        llm_provider=os.environ.get("LLM_PROVIDER") or "model",
        llm_allow_fallback=_env_bool("LLM_ALLOW_FALLBACK", False),
        model_base_url=os.environ.get("MODEL_BASE_URL") or None,
        model_api_key=os.environ.get("MODEL_API_KEY") or None,
        model_name=os.environ.get("MODEL_NAME") or "model",
        model_timeout_seconds=_env_int("MODEL_TIMEOUT_SECONDS", 120),
        radar_allow_real_submissions=_env_bool("RADAR_ALLOW_REAL_SUBMISSIONS", False),
        radar_fixture_mode=_env_bool("RADAR_FIXTURE_MODE", True),
    )
