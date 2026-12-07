"""Strict local YAML configuration; no credential values are serialized."""

from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Annotated, Literal, Optional
from urllib.parse import urlsplit

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)


def parse_duration(value: object) -> float:
    """Accept positive seconds or a duration such as 10s, 30m, 2h."""
    if isinstance(value, bool):
        raise ValueError("expected a positive duration such as 10s, 30m, or 2h")
    if isinstance(value, (float, int)):
        seconds = float(value)
    elif isinstance(value, str):
        match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smh])\s*", value)
        if not match:
            raise ValueError("expected a duration such as 10s, 30m, or 2h")
        seconds = float(match[1]) * {"s": 1, "m": 60, "h": 3600}[match[2]]
    else:
        raise ValueError("expected a duration such as 10s, 30m, or 2h")
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("duration must be finite and greater than zero")
    return seconds


Duration = Annotated[float, BeforeValidator(parse_duration)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_default=True, allow_inf_nan=False)


class DetectionConfig(StrictModel):
    sample_interval: Duration = 10.0
    gpu_util_threshold: int = Field(5, ge=0, le=100, strict=True)
    mem_util_threshold: int = Field(5, ge=0, le=100, strict=True)
    idle_window: Duration = 1800.0
    idle_fraction: float = Field(0.95, gt=0, le=1)
    max_active_burst: Duration = 60.0
    network_keepalive_mbps: float = Field(5.0, gt=0)
    startup_grace: Duration = 1200.0
    keepalive_processes: list[str] = Field(default_factory=list)

    @field_validator("keepalive_processes")
    @classmethod
    def regexes(cls, value: list[str]) -> list[str]:
        for pattern in value:
            if len(pattern) > 256:
                raise ValueError("keep-alive regex must be at most 256 characters")
            try:
                re.compile(pattern)
            except re.error:
                raise ValueError("invalid keep-alive regular expression") from None
        return value

    @model_validator(mode="after")
    def window_bounds(self) -> DetectionConfig:
        if self.idle_window < self.sample_interval:
            raise ValueError("idle_window must be at least sample_interval")
        return self


class ActionConfig(StrictModel):
    cancel_window: Duration = 600.0
    pre_stop_hook: Optional[str] = None
    pre_stop_hook_timeout: Duration = 300.0
    on_hook_failure: Literal["abort", "continue"] = "abort"
    mode: Literal["stop", "terminate"] = "stop"
    full_machine_gpu_uuids: list[str] = Field(default_factory=list)

    @field_validator("full_machine_gpu_uuids")
    @classmethod
    def machine_inventory(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)) or any(
            not re.fullmatch(r"GPU-[A-Za-z0-9-]{1,128}", item) for item in value
        ):
            raise ValueError("declare unique full physical GPU UUIDs; MIG is unsupported")
        return value


class DiagnosisConfig(StrictModel):
    enabled: bool = True
    window: Duration = 300.0
    min_coverage: float = Field(0.8, gt=0, le=1)
    holding_idle_fraction: float = Field(0.9, gt=0, le=1)
    holding_memory_mb: int = Field(256, ge=1, strict=True)
    low_util_threshold: float = Field(40, ge=0, le=100)
    cpu_threshold: float = Field(80, gt=0)
    cpu_high_fraction: float = Field(0.5, gt=0, le=1)
    min_cycles: int = Field(3, ge=1, strict=True)
    max_busy_burst: Duration = 60.0
    partial_idle_fraction: float = Field(0.8, gt=0, le=1)
    peer_busy_fraction: float = Field(0.2, gt=0, le=1)


class AttributionConfig(StrictModel):
    enabled: bool = False


class NotifyConfig(StrictModel):
    slack_webhook_env: Optional[str] = None
    discord_webhook_env: Optional[str] = None
    ntfy_topic_env: Optional[str] = None
    ntfy_base_url: str = "https://ntfy.sh"
    notify_in_dry_run: bool = True
    cooldown: Duration = 1800.0

    @field_validator("ntfy_base_url")
    @classmethod
    def topic_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        local_http = parsed.scheme == "http" and parsed.hostname in {
            "localhost",
            "127.0.0.1",
            "::1",
        }
        if (
            not parsed.hostname
            or (parsed.scheme != "https" and not local_http)
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "use a non-secret HTTPS base URL, or explicit loopback HTTP for local testing"
            )
        return value.rstrip("/")

    @field_validator("slack_webhook_env", "discord_webhook_env", "ntfy_topic_env")
    @classmethod
    def env_name(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
            raise ValueError("use an environment-variable name, not a secret value")
        return value


class RunpodConfig(StrictModel):
    api_key_env: str = "RUNPOD_API_KEY"

    @field_validator("api_key_env")
    @classmethod
    def env_name(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
            raise ValueError("use an environment-variable name")
        return value


class GenericConfig(StrictModel):
    stop_command: Optional[str] = None
    terminate_command: Optional[str] = None


class VastConfig(RunpodConfig):
    api_key_env: str = "CONTAINER_API_KEY"


class ProviderConfig(StrictModel):
    allow_metadata_detection: bool = False
    runpod: RunpodConfig = Field(default_factory=RunpodConfig)
    vast: VastConfig = Field(default_factory=VastConfig)
    aws: StrictModel = Field(default_factory=StrictModel)
    gcp: StrictModel = Field(default_factory=StrictModel)
    generic: GenericConfig = Field(default_factory=GenericConfig)


class StorageConfig(StrictModel):
    retention_days: int = Field(30, ge=1, strict=True)


class Config(StrictModel):
    enforce: bool = False
    provider: Literal["auto", "runpod", "aws", "gcp", "vast", "generic", "none"] = "auto"
    price_per_hour: Optional[float] = Field(None, ge=0)
    savings_cap_hours: float = Field(12.0, gt=0)
    detection: DetectionConfig = Field(default_factory=DetectionConfig)
    diagnosis: DiagnosisConfig = Field(default_factory=DiagnosisConfig)
    attribution: AttributionConfig = Field(default_factory=AttributionConfig)
    action: ActionConfig = Field(default_factory=ActionConfig)
    notify: NotifyConfig = Field(default_factory=NotifyConfig)
    providers: ProviderConfig = Field(default_factory=ProviderConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)

    @model_validator(mode="after")
    def diagnosis_window(self) -> Config:
        if self.diagnosis.enabled and self.diagnosis.window < 2 * self.detection.sample_interval:
            # Preserve the exact field path for the secret-safe CLI formatter.
            # https://docs.pydantic.dev/latest/api/pydantic_core/#pydantic_core.ValidationError.from_exception_data
            raise ValidationError.from_exception_data(
                "Config",
                [
                    {
                        "type": "value_error",
                        "loc": ("diagnosis", "window"),
                        "input": self.diagnosis.window,
                        "ctx": {
                            "error": ValueError("must be at least twice detection.sample_interval")
                        },
                    }
                ],
            )
        return self


def resolve_home(explicit: Path | None = None) -> Path:
    return (explicit or Path(os.environ.get("IDLESTOP_HOME", "~/.idlestop"))).expanduser().resolve()


def load_config(home: Path) -> Config:
    path = home / "config.yaml"
    if not path.exists():
        return Config()
    data: object = yaml.safe_load(path.read_text())
    if data is None:
        data = {}
    return Config.model_validate(data)


def save_config(home: Path, config: Config) -> None:
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = home / "config.yaml"
    # Exclusive creation deliberately refuses to overwrite an existing configuration.
    with path.open("x") as stream:
        stream.write("# Durations below are seconds; 10s, 30m, and 2h are also accepted.\n")
        yaml.safe_dump(config.model_dump(mode="json"), stream, sort_keys=False)
    path.chmod(0o600)
