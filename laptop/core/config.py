"""Configuration loading and validation for MotoPilot."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class ConfigError(ValueError):
    """Raised when a configuration file is missing or invalid."""


@dataclass(frozen=True)
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    require_auth: bool = True


@dataclass(frozen=True)
class ApprovalConfig:
    default_ttl_seconds: int = 300
    single_use: bool = True
    bind_to_operation_hash: bool = True


@dataclass(frozen=True)
class ExecutionConfig:
    default_timeout_seconds: int = 30
    max_output_bytes: int = 65536
    allow_shell_interpolation: bool = False
    dry_run: bool = False


@dataclass(frozen=True)
class PermissionsConfig:
    version: int = 1
    server: ServerConfig = field(default_factory=ServerConfig)
    approval: ApprovalConfig = field(default_factory=ApprovalConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    level_1_allowlist: tuple[str, ...] = ()
    prohibited_operations: tuple[str, ...] = (
        "arbitrary_shell",
        "unrestricted_root_shell",
        "raw_shell_interpolation",
    )


@dataclass(frozen=True)
class MobileConfig:
    qwen_host: str = "127.0.0.1"
    qwen_port: int = 8080
    max_concurrent_llm: int = 1
    max_concurrent_whisper: int = 1
    ram_soft_limit_mb: int = 2560
    request_timeout_seconds: int = 30


@dataclass(frozen=True)
class WorkerSettings:
    enabled: bool = False
    diagnostic_timeout_seconds: int = 15
    repair_timeout_seconds: int = 30


@dataclass(frozen=True)
class WorkersConfig:
    version: int = 1
    mobile: MobileConfig = field(default_factory=MobileConfig)
    workers: dict[str, WorkerSettings] = field(default_factory=dict)


@dataclass(frozen=True)
class AppConfig:
    permissions: PermissionsConfig
    workers: WorkersConfig


def _load_yaml_dict(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Configuration file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Expected mapping at root of {path}")
    return data


def _require_positive_int(value: Any, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ConfigError(f"{name} must be a positive integer, got {value!r}")
    return value


def load_permissions_config(path: Path) -> PermissionsConfig:
    """Load and validate permissions.yaml."""
    raw = _load_yaml_dict(path)
    srv_raw = raw.get("server", {})
    app_raw = raw.get("approval", {})
    exe_raw = raw.get("execution", {})

    if exe_raw.get("allow_shell_interpolation", False):
        raise ConfigError("execution.allow_shell_interpolation must remain false")

    server = ServerConfig(
        host=str(srv_raw.get("host", "127.0.0.1")),
        port=_require_positive_int(srv_raw.get("port", 8765), "server.port"),
        require_auth=bool(srv_raw.get("require_auth", True)),
    )
    approval = ApprovalConfig(
        default_ttl_seconds=_require_positive_int(
            app_raw.get("default_ttl_seconds", 300), "approval.default_ttl_seconds"
        ),
        single_use=bool(app_raw.get("single_use", True)),
        bind_to_operation_hash=bool(app_raw.get("bind_to_operation_hash", True)),
    )
    execution = ExecutionConfig(
        default_timeout_seconds=_require_positive_int(
            exe_raw.get("default_timeout_seconds", 30),
            "execution.default_timeout_seconds",
        ),
        max_output_bytes=_require_positive_int(
            exe_raw.get("max_output_bytes", 65536), "execution.max_output_bytes"
        ),
        allow_shell_interpolation=False,
        dry_run=bool(exe_raw.get("dry_run", False)),
    )

    allowlist = tuple(str(item) for item in raw.get("level_1_allowlist", []))
    prohibited = tuple(str(item) for item in raw.get("prohibited_operations", []))

    return PermissionsConfig(
        version=_require_positive_int(raw.get("version", 1), "version"),
        server=server,
        approval=approval,
        execution=execution,
        level_1_allowlist=allowlist,
        prohibited_operations=prohibited,
    )


def load_workers_config(path: Path) -> WorkersConfig:
    """Load and validate workers.yaml."""
    raw = _load_yaml_dict(path)
    mob_raw = raw.get("mobile", {})
    mobile = MobileConfig(
        qwen_host=str(mob_raw.get("qwen_host", "127.0.0.1")),
        qwen_port=_require_positive_int(mob_raw.get("qwen_port", 8080), "mobile.qwen_port"),
        max_concurrent_llm=_require_positive_int(
            mob_raw.get("max_concurrent_llm", 1), "mobile.max_concurrent_llm"
        ),
        max_concurrent_whisper=_require_positive_int(
            mob_raw.get("max_concurrent_whisper", 1), "mobile.max_concurrent_whisper"
        ),
        ram_soft_limit_mb=_require_positive_int(
            mob_raw.get("ram_soft_limit_mb", 2560), "mobile.ram_soft_limit_mb"
        ),
        request_timeout_seconds=_require_positive_int(
            mob_raw.get("request_timeout_seconds", 30), "mobile.request_timeout_seconds"
        ),
    )

    workers_raw = raw.get("workers", {})
    if not isinstance(workers_raw, dict):
        raise ConfigError("workers must be a mapping")

    workers: dict[str, WorkerSettings] = {}
    for name, cfg in workers_raw.items():
        if not isinstance(cfg, dict):
            raise ConfigError(f"workers.{name} must be a mapping")
        workers[str(name)] = WorkerSettings(
            enabled=bool(cfg.get("enabled", False)),
            diagnostic_timeout_seconds=_require_positive_int(
                cfg.get("diagnostic_timeout_seconds", 15),
                f"workers.{name}.diagnostic_timeout_seconds",
            ),
            repair_timeout_seconds=_require_positive_int(
                cfg.get("repair_timeout_seconds", 30),
                f"workers.{name}.repair_timeout_seconds",
            ),
        )

    return WorkersConfig(
        version=_require_positive_int(raw.get("version", 1), "version"),
        mobile=mobile,
        workers=workers,
    )


def load_app_config(config_dir: Path | str = Path("configs")) -> AppConfig:
    """Load both permissions.yaml and workers.yaml from a directory."""
    base = Path(config_dir)
    return AppConfig(
        permissions=load_permissions_config(base / "permissions.yaml"),
        workers=load_workers_config(base / "workers.yaml"),
    )
