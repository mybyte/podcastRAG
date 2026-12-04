"""LLM provider selection for lexRAG."""

from __future__ import annotations

import os

from google.adk.models.lite_llm import LiteLlm
from google.adk.models import BaseLlm

MODEL = "openai/FW-DeepSeek-V4.1-Flash"


def build_llm(temperature: float = 0) -> BaseLlm:
    api_key = os.environ.get("LLM_API_KEY", "")
    if not api_key:
        raise RuntimeError("LLM_API_KEY is missing; add it to .env or project secrets")
    # Endpoint deployments use opaque aliases whose model family cannot be
    # inferred, so the provider default governs; the LangGraph gateway builders
    # omit temperature for the same reason.
    return LiteLlm(
        model=MODEL,
        api_key=api_key,
        api_base="https://grove-gateway-prod.azure-api.net/grove-foundry-prod/openai/v1",
        extra_headers={"api-key": api_key},
    )
