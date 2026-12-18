"""Configuration loading and strict validation for MotoPilot."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from laptop.integrations.mobile_worker.client import validate_mobile_loopback_url
from laptop.integrations.mobile_worker.exceptions import MobileWorkerSecurityError
from laptop.integrations.phonebox.client import validate_loopback_url
from laptop.integrations.phonebox.exceptions import PhoneBoxSecurityError

SUPPORTED_CONFIG_VERSION = 1
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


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
    max_concurrent_native: int = 4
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
class PhoneBoxConfig:
    enabled: bool = False
    base_url: str = "http://127.0.0.1:8765"
    timeout_seconds: int = 3
    snapshot_max_age_seconds: int = 5
    max_response_bytes: int = 1048576


@dataclass(frozen=True)
class MobileWorkerConfig:
    enabled: bool = False
    base_url: str = "http://127.0.0.1:8787"
    token: str | None = None
    timeout_seconds: int = 5
    max_response_bytes: int = 1048576


@dataclass(frozen=True)
class IntegrationsConfig:
    phonebox: PhoneBoxConfig = field(default_factory=PhoneBoxConfig)
    mobile_worker: MobileWorkerConfig = field(default_factory=MobileWorkerConfig)


@dataclass(frozen=True)
class WorkersConfig:
    version: int = 1
    mobile: MobileConfig = field(default_factory=MobileConfig)
    workers: dict[str, WorkerSettings] = field(default_factory=dict)
    integrations: IntegrationsConfig = field(default_factory=IntegrationsConfig)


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


def _require_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be a boolean, got {type(value).__name__}")
    return value


def _require_positive_int(value: Any, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ConfigError(f"{name} must be a positive integer, got {value!r}")
    return value


def _require_port(value: Any, name: str) -> int:
    port = _require_positive_int(value, name)
    if port > 65535:
        raise ConfigError(f"{name} must be in range 1-65535, got {port}")
    return port


def _require_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{name} must be a non-empty string")
    return value.strip()


def _require_str_list(value: Any, name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ConfigError(f"{name} must be a list of strings")
    return tuple(_require_str(item, f"{name}[]") for item in value)


def _require_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{name} must be a mapping")
    return value


def load_permissions_config(path: Path) -> PermissionsConfig:
    """Load and strictly validate permissions.yaml."""
    raw = _load_yaml_dict(path)
    version = _require_positive_int(raw.get("version", 1), "version")
    if version != SUPPORTED_CONFIG_VERSION:
        raise ConfigError(
            f"Unsupported config version {version}; expected {SUPPORTED_CONFIG_VERSION}"
        )

    srv_raw = _require_mapping(raw.get("server", {}), "server")
    app_raw = _require_mapping(raw.get("approval", {}), "approval")
    exe_raw = _require_mapping(raw.get("execution", {}), "execution")

    allow_interp = _require_bool(
        exe_raw.get("allow_shell_interpolation", False),
        "execution.allow_shell_interpolation",
    )
    if allow_interp:
        raise ConfigError("execution.allow_shell_interpolation must remain false")

    host = _require_str(srv_raw.get("host", "127.0.0.1"), "server.host")
    port = _require_port(srv_raw.get("port", 8765), "server.port")
    require_auth = _require_bool(srv_raw.get("require_auth", True), "server.require_auth")
    if host not in LOOPBACK_HOSTS and not require_auth:
        raise ConfigError("Non-loopback server.host requires server.require_auth: true")

    server = ServerConfig(host=host, port=port, require_auth=require_auth)
    approval = ApprovalConfig(
        default_ttl_seconds=_require_positive_int(
            app_raw.get("default_ttl_seconds", 300), "approval.default_ttl_seconds"
        ),
        single_use=_require_bool(app_raw.get("single_use", True), "approval.single_use"),
        bind_to_operation_hash=_require_bool(
            app_raw.get("bind_to_operation_hash", True),
            "approval.bind_to_operation_hash",
        ),
    )
    execution = ExecutionConfig(
        default_timeout_seconds=_require_positive_int(
            exe_raw.get("default_timeout_seconds", 30),
            "execution.default_timeout_seconds",
        ),
        max_output_bytes=_require_positive_int(
            exe_raw.get("max_output_bytes", 65536), "execution.max_output_bytes"
        ),
        max_concurrent_native=_require_positive_int(
            exe_raw.get("max_concurrent_native", 4), "execution.max_concurrent_native"
        ),
        allow_shell_interpolation=False,
        dry_run=_require_bool(exe_raw.get("dry_run", False), "execution.dry_run"),
    )

    allowlist = _require_str_list(raw.get("level_1_allowlist", []), "level_1_allowlist")
    prohibited = _require_str_list(raw.get("prohibited_operations", []), "prohibited_operations")

    return PermissionsConfig(
        version=version,
        server=server,
        approval=approval,
        execution=execution,
        level_1_allowlist=allowlist,
        prohibited_operations=prohibited,
    )


def load_workers_config(path: Path) -> WorkersConfig:
    """Load and strictly validate workers.yaml."""
    raw = _load_yaml_dict(path)
    version = _require_positive_int(raw.get("version", 1), "version")
    if version != SUPPORTED_CONFIG_VERSION:
        raise ConfigError(
            f"Unsupported config version {version}; expected {SUPPORTED_CONFIG_VERSION}"
        )

    mob_raw = _require_mapping(raw.get("mobile", {}), "mobile")
    mobile = MobileConfig(
        qwen_host=_require_str(mob_raw.get("qwen_host", "127.0.0.1"), "mobile.qwen_host"),
        qwen_port=_require_port(mob_raw.get("qwen_port", 8080), "mobile.qwen_port"),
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

    workers_raw = _require_mapping(raw.get("workers", {}), "workers")
    workers: dict[str, WorkerSettings] = {}
    for name, cfg in workers_raw.items():
        worker_name = _require_str(name, "workers.<key>")
        cfg_map = _require_mapping(cfg, f"workers.{worker_name}")
        workers[worker_name] = WorkerSettings(
            enabled=_require_bool(cfg_map.get("enabled", False), f"workers.{worker_name}.enabled"),
            diagnostic_timeout_seconds=_require_positive_int(
                cfg_map.get("diagnostic_timeout_seconds", 15),
                f"workers.{worker_name}.diagnostic_timeout_seconds",
            ),
            repair_timeout_seconds=_require_positive_int(
                cfg_map.get("repair_timeout_seconds", 30),
                f"workers.{worker_name}.repair_timeout_seconds",
            ),
        )

    integ_raw = _require_mapping(raw.get("integrations", {}), "integrations")
    pb_raw = _require_mapping(integ_raw.get("phonebox", {}), "integrations.phonebox")
    pb_url = _require_str(
        pb_raw.get("base_url", "http://127.0.0.1:8765"),
        "integrations.phonebox.base_url",
    )
    try:
        pb_url = validate_loopback_url(pb_url)
    except PhoneBoxSecurityError as exc:
        raise ConfigError(str(exc)) from exc

    phonebox = PhoneBoxConfig(
        enabled=_require_bool(pb_raw.get("enabled", False), "integrations.phonebox.enabled"),
        base_url=pb_url,
        timeout_seconds=_require_positive_int(
            pb_raw.get("timeout_seconds", 3), "integrations.phonebox.timeout_seconds"
        ),
        snapshot_max_age_seconds=_require_positive_int(
            pb_raw.get("snapshot_max_age_seconds", 5),
            "integrations.phonebox.snapshot_max_age_seconds",
        ),
        max_response_bytes=_require_positive_int(
            pb_raw.get("max_response_bytes", 1048576),
            "integrations.phonebox.max_response_bytes",
        ),
    )

    mw_raw = _require_mapping(integ_raw.get("mobile_worker", {}), "integrations.mobile_worker")
    if "token" in mw_raw:
        raise ConfigError(
            "integrations.mobile_worker.token must not be stored in YAML; "
            "use MOTOPILOT_MOBILE_TOKEN"
        )
    mw_url = _require_str(
        mw_raw.get("base_url", "http://127.0.0.1:8787"),
        "integrations.mobile_worker.base_url",
    )
    try:
        mw_url = validate_mobile_loopback_url(mw_url)
    except MobileWorkerSecurityError as exc:
        raise ConfigError(str(exc)) from exc

    env_token = os.environ.get("MOTOPILOT_MOBILE_TOKEN", "").strip() or None
    mobile_worker = MobileWorkerConfig(
        enabled=_require_bool(mw_raw.get("enabled", False), "integrations.mobile_worker.enabled"),
        base_url=mw_url,
        token=env_token,
        timeout_seconds=_require_positive_int(
            mw_raw.get("timeout_seconds", 5), "integrations.mobile_worker.timeout_seconds"
        ),
        max_response_bytes=_require_positive_int(
            mw_raw.get("max_response_bytes", 1048576),
            "integrations.mobile_worker.max_response_bytes",
        ),
    )

    return WorkersConfig(
        version=version,
        mobile=mobile,
        workers=workers,
        integrations=IntegrationsConfig(phonebox=phonebox, mobile_worker=mobile_worker),
    )


def load_app_config(config_dir: Path | str = Path("configs")) -> AppConfig:
    """Load both permissions.yaml and workers.yaml from a directory."""
    base = Path(config_dir)
    return AppConfig(
        permissions=load_permissions_config(base / "permissions.yaml"),
        workers=load_workers_config(base / "workers.yaml"),
    )
