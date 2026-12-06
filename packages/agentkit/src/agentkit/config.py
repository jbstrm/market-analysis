"""Environment-driven configuration.

Rule: application code reads configuration ONLY from environment variables.
The platform decides where values come from:
  - laptop:          config/local.env (docker compose --env-file, or `set -a; . config/local.env`)
  - Azure:           Container Apps env vars + Key Vault secret references
  - other clouds:    their equivalent (ECS task defs, Cloud Run env, k8s Secrets)
"""

from __future__ import annotations

import os

# Environment variables that select the Claude provider. The Claude Agent SDK /
# Claude Code CLI reads these directly; we only inspect them for logging.
_PROVIDER_FLAGS = {
    "CLAUDE_CODE_USE_FOUNDRY": "microsoft-foundry",
    "CLAUDE_CODE_USE_BEDROCK": "amazon-bedrock",
    "CLAUDE_CODE_USE_VERTEX": "google-vertex",
}


def env(name: str, default: str | None = None, *, required: bool = False) -> str | None:
    value = os.environ.get(name, default)
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: list[str] | None = None, sep: str = ",") -> list[str]:
    value = os.environ.get(name)
    if not value:
        return list(default or [])
    return [item.strip() for item in value.split(sep) if item.strip()]


def claude_provider() -> str:
    """Which Claude provider the current environment points at (for logs/telemetry only)."""
    for flag, name in _PROVIDER_FLAGS.items():
        if env_bool(flag):
            return name
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic-api"
    return "unconfigured"
