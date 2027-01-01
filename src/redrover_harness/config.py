"""Process configuration. Cluster values arrive as environment variables."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    environment_id: str = Field(default="local", alias="ENVIRONMENT_ID")
    client_id: str = Field(default="local", alias="CLIENT_ID")
    listen_host: str = Field(default="0.0.0.0", alias="LISTEN_HOST")
    listen_port: int = Field(default=8080, alias="LISTEN_PORT")
    registry_dir: Path = Field(default=ROOT.parent / "red-rover-hub" / "corpus" / "registry", alias="REGISTRY_DIR")
    eval_dir: Path = Field(default=ROOT / "evals", alias="EVAL_DIR")
    store_backend: str = Field(default="memory", alias="STORE_BACKEND")
    clickhouse_host: str = Field(default="", alias="CLICKHOUSE_HOST")
    clickhouse_port: int = Field(default=8123, alias="CLICKHOUSE_PORT")
    clickhouse_user: str = Field(default="agents_writer", alias="CLICKHOUSE_USER")
    clickhouse_password: str = Field(default="", alias="CLICKHOUSE_PASSWORD")
    gateway_url: str = Field(default="", alias="GATEWAY_URL")
    document_hub_url: str = Field(default="", alias="DOCUMENT_HUB_URL")
    litellm_url: str = Field(default="", alias="LITELLM_URL")
    litellm_api_key: str = Field(default="", alias="LITELLM_API_KEY")
    litellm_model: str = Field(default="decision", alias="LITELLM_MODEL")
    mcp_base_url: str = Field(default="", alias="MCP_BASE_URL")
    exa_api_key: str = Field(default="", alias="EXA_API_KEY")
    exa_base_url: str = Field(default="https://api.exa.ai", alias="EXA_BASE_URL")
    registry_url: str = Field(default="", alias="REGISTRY_URL")
    session_url: str = Field(default="", alias="SESSION_URL")
    eval_url: str = Field(default="", alias="EVAL_URL")
    harness_url: str = Field(default="", alias="HARNESS_URL")
    nats_url: str = Field(default="", alias="NATS_URL")
    issuer_url: str = Field(default="", alias="ISSUER_URL")
    require_auth: bool = Field(default=False, alias="REQUIRE_AUTH")
    token_audience: str = Field(default="agent-harness", alias="TOKEN_AUDIENCE")
    jwks_url: str = Field(default="", alias="JWKS_URL")
    rbac_url: str = Field(default="http://rbac.foundations.svc:8080", alias="RBAC_URL")
    bedrock_enabled: bool = Field(default=True, alias="BEDROCK_ENABLED")
    docs_root: Path = Field(default=ROOT / ".docs", alias="DOCS_ROOT")
    process: str = Field(default="all", alias="HARNESS_PROCESS")


def load_settings() -> Settings:
    return Settings()
