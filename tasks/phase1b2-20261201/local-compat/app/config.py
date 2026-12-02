from __future__ import annotations

import ipaddress
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, UUID4, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


CONFIG_PATH = Path(os.environ.get("JARVIS_CONFIG_PATH", Path(__file__).resolve().parent.parent / "config.yaml"))
OLLAMA_BASE_URL_ENV = "JARVIS_OLLAMA_BASE_URL"
API_TOKEN_ENV = "JARVIS_API_TOKEN"


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized == "localhost":
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _is_loopback_origin(origin: str) -> bool:
    try:
        parsed = urlsplit(origin.strip())
        port = parsed.port
    except ValueError:
        return False
    return bool(
        parsed.scheme in {"http", "https"}
        and parsed.hostname
        and _is_loopback_host(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
        and parsed.path in {"", "/"}
        and not parsed.query
        and not parsed.fragment
        and (port is None or 1 <= port <= 65535)
    )


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class ModelsConfig(StrictModel):
    main: str
    coder: str
    router: str
    vision: str
    ollama_base_url: str
    ollama_read_timeout_seconds: float = Field(default=600.0, ge=0.1, le=600.0)
    nexus_cpu_profile: bool = False
    main_context: int
    coder_context: int
    router_context: int
    vision_context: int


class SafetyConfig(StrictModel):
    approval_mode: str
    dry_run: bool
    confidence_threshold: float
    max_tool_chain: int


class VoiceConfig(StrictModel):
    desktop_session_id: UUID4 | None = None
    wake_word_model: str
    wake_word_sensitivity: float
    vad_aggressiveness: int
    stt_model: str
    stt_device: str
    stt_compute_type: str
    tts_engine: str
    voice_clone_path: str
    piper_model_path: str
    piper_config_path: str
    kokoro_voice: str
    kokoro_speed: float
    push_to_talk_key: str
    dictation_enabled: bool
    dictation_hotkey: str
    dictation_type_out: bool
    input_device_index: int
    output_device_index: int


class BootConfig(StrictModel):
    enabled: bool
    music_file: str
    music_volume: float
    animation_delay_ms: int
    status_report: bool
    report_items: list[str]


class ServerConfig(StrictModel):
    host: str
    port: int
    websocket_path: str
    ue5_enabled: bool
    cors_origins: list[str]
    tailscale_hostname: str
    api_token: str = ""
    remote_access_enabled: bool = False
    enable_voice_on_startup: bool = False
    enable_hotkey_listener: bool = False

    @model_validator(mode="after")
    def validate_localhost_default(self) -> "ServerConfig":
        is_loopback = _is_loopback_host(self.host)
        if any(origin.strip() == "*" for origin in self.cors_origins):
            raise ValueError("server.cors_origins must not contain a wildcard origin")
        if not self.remote_access_enabled and not is_loopback:
            raise ValueError(
                "server.host must be localhost/loopback unless server.remote_access_enabled is true"
            )
        if not self.remote_access_enabled:
            non_loopback_origins = [
                origin for origin in self.cors_origins if not _is_loopback_origin(origin)
            ]
            if non_loopback_origins:
                raise ValueError(
                    "server.cors_origins must contain only localhost/loopback origins "
                    "unless server.remote_access_enabled is true"
                )
        if (self.remote_access_enabled or not is_loopback) and not self.api_token.strip():
            raise ValueError(
                "remote/non-loopback server access requires a non-empty server.api_token "
                "or JARVIS_API_TOKEN"
            )
        return self


class ResourceModeConfig(StrictModel):
    enabled: bool = False
    idle_timeout_minutes: int = 10
    deep_sleep_timeout_minutes: int = 60
    keep_wake_listener_in_light_sleep: bool = True
    keep_wake_listener_in_deep_sleep: bool = False
    auto_light_sleep: bool = False
    auto_deep_sleep: bool = False
    stop_server_on_auto_deep_sleep: bool = True
    preload_primary_model_on_wake: bool = False
    preload_keep_alive: str = "5m"


class MemoryConfig(StrictModel):
    mem0_enabled: bool
    mem0_base_url: str
    chromadb_enabled: bool
    chromadb_path: str
    chromadb_collection: str
    index_paths: list[str]
    graphiti_enabled: bool
    neo4j_uri: str
    neo4j_user: str
    neo4j_password_env: str


class ToolsConfig(StrictModel):
    obsidian_enabled: bool
    obsidian_vault_path: str


class RoutingConfig(StrictModel):
    embedding_enabled: bool
    embedding_model: str
    embedding_top_k: int


class AgentConfig(StrictModel):
    hermes_enabled: bool
    hermes_cli_path: str
    hermes_workspace: str
    max_concurrent_tasks: int
    task_timeout_seconds: int
    checkpoint_interval_seconds: int


class CommsConfig(StrictModel):
    discord_enabled: bool
    discord_token: str
    discord_channel_id: str
    telegram_enabled: bool
    telegram_token: str
    telegram_chat_id: str
    require_approval_for_remote: bool


class ComputerConfig(StrictModel):
    use_open_computer_use: bool
    screenshot_format: str
    screenshot_quality: int
    gesture_enabled: bool
    gesture_camera_index: int


class PathsConfig(StrictModel):
    skills_file: str | None = None
    conversations_dir: str | None = None
    projects_dir: str
    downloads_dir: str
    datasheets_dir: str
    logs_dir: str
    models_dir: str
    assets_dir: str


class LoggingConfig(StrictModel):
    audit_log: str
    level: str
    log_to_file: bool
    log_file: str
    max_log_size_mb: int


class OpenJarvisConfig(StrictModel):
    trace_logging_enabled: bool
    optimization_enabled: bool
    traces_dir: str


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="forbid", hide_input_in_errors=True)

    models: ModelsConfig
    safety: SafetyConfig
    voice: VoiceConfig
    boot: BootConfig
    server: ServerConfig
    resource_mode: ResourceModeConfig
    memory: MemoryConfig
    tools: ToolsConfig
    routing: RoutingConfig
    agent: AgentConfig
    comms: CommsConfig
    computer: ComputerConfig
    paths: PathsConfig
    logging: LoggingConfig
    openjarvis: OpenJarvisConfig


def load_settings(config_path: Path = CONFIG_PATH) -> Settings:
    resolved_path = config_path.resolve()

    if not resolved_path.is_file():
        raise FileNotFoundError(f"Config file not found: {resolved_path}")

    try:
        with resolved_path.open("r", encoding="utf-8") as config_file:
            raw_config: Any = yaml.safe_load(config_file)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in config file {resolved_path}: {exc}") from exc
    except OSError as exc:
        raise OSError(f"Unable to read config file {resolved_path}: {exc}") from exc

    if not isinstance(raw_config, dict):
        raise ValueError(
            f"Invalid config structure in {resolved_path}: expected a YAML mapping at the top level."
        )

    if os.environ.get(OLLAMA_BASE_URL_ENV) and isinstance(raw_config.get("models"), dict):
        raw_config["models"]["ollama_base_url"] = os.environ[OLLAMA_BASE_URL_ENV]

    if API_TOKEN_ENV in os.environ and isinstance(raw_config.get("server"), dict):
        raw_config["server"]["api_token"] = os.environ[API_TOKEN_ENV]

    try:
        return Settings.model_validate(raw_config)
    except ValidationError as exc:
        raise ValueError(f"Invalid config file {resolved_path}: {exc}") from exc


settings = load_settings()
