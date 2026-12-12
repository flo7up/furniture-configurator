"""Where Claude runs: the Claude API (default) or Microsoft Foundry.

Claude API: `ant auth login` or ANTHROPIC_API_KEY on the machine running `fc serve`.

Microsoft Foundry: set ANTHROPIC_FOUNDRY_RESOURCE (the Foundry resource name, as in
https://<resource>.services.ai.azure.com) or ANTHROPIC_FOUNDRY_BASE_URL. The model names (FC_MODEL,
FC_TEAM_MODEL, FC_GRADER_MODEL) are then deployment names in that resource. Credentials are
ANTHROPIC_FOUNDRY_API_KEY when set, otherwise Microsoft Entra ID through azure-identity (the `azure`
extra): a managed identity in Azure, or `az login` on a workstation. The identity needs the
Cognitive Services User role on the Foundry resource.

Server-side refusal fallbacks are a Claude API feature; on Foundry requests go without them.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

FALLBACK_BETA = "server-side-fallback-2026-07-01"
ENTRA_SCOPE = "https://ai.azure.com/.default"


def on_foundry() -> bool:
    return bool(os.environ.get("ANTHROPIC_FOUNDRY_RESOURCE") or os.environ.get("ANTHROPIC_FOUNDRY_BASE_URL"))


def provider_name() -> str:
    return "foundry" if on_foundry() else "claude-api"


def fallback_args() -> dict[str, Any]:
    """Request arguments that let a declined request fall back to another model, where supported."""
    return {} if on_foundry() else {"betas": [FALLBACK_BETA], "fallbacks": "default"}


def credentials_hint() -> str:
    """Empty when credentials look present, else what to do (without calling the API)."""
    if on_foundry():
        if os.environ.get("ANTHROPIC_FOUNDRY_API_KEY"):
            return ""
        try:
            import azure.identity  # noqa: F401
        except ImportError:
            return ("Microsoft Foundry needs ANTHROPIC_FOUNDRY_API_KEY or the azure extra "
                    "(azure-identity) for Entra ID sign-in.")
        return ""
    if any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")):
        return ""
    config = Path(os.environ.get("ANTHROPIC_CONFIG_DIR", Path.home() / ".config" / "anthropic"))
    if config.is_dir():
        return ""
    return ("No Claude API credentials on the server. Run `ant auth login` or set ANTHROPIC_API_KEY, "
            "then restart `fc serve`.")


def entra_token_provider() -> Any:
    """An async callable that returns a Microsoft Entra ID token for Foundry, refreshed as needed."""
    from azure.identity import DefaultAzureCredential, get_bearer_token_provider

    get_token = get_bearer_token_provider(DefaultAzureCredential(), ENTRA_SCOPE)

    async def token() -> str:
        # azure-identity's sync credential caches the token; refreshing it does blocking I/O.
        return await asyncio.to_thread(get_token)

    return token


def make_client() -> Any:
    """The async client for wherever Claude runs here."""
    import anthropic

    if not on_foundry():
        return anthropic.AsyncAnthropic()
    if os.environ.get("ANTHROPIC_FOUNDRY_API_KEY"):
        return anthropic.AsyncAnthropicFoundry()
    return anthropic.AsyncAnthropicFoundry(azure_ad_token_provider=entra_token_provider())
