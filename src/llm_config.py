from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv_if_present() -> None:
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


_load_dotenv_if_present()


@dataclass(frozen=True)
class ModelEndpointConfig:
    provider_name: str
    model_id: str
    base_url: str
    api_key_env_var: str
    temperature: float = 0.0
    max_tokens: int = 2048
    supports_native_tools: bool = True
    supports_json_schema: bool = True
    input_cost_per_1m_usd: float = 0.0
    output_cost_per_1m_usd: float = 0.0

    def get_api_key(self) -> str:
        return os.environ.get(self.api_key_env_var, "local-no-key-required")


MODEL_REGISTRY = {
    "deepseek-chat": ModelEndpointConfig(
        provider_name="DeepSeek API",
        model_id="deepseek-chat",
        base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
        api_key_env_var="DEEPSEEK_API_KEY",
        temperature=0.0,
        max_tokens=2048,
        supports_native_tools=True,
        supports_json_schema=True,
        input_cost_per_1m_usd=0.27,
        output_cost_per_1m_usd=1.10,
    ),
    "deepseek-flash": ModelEndpointConfig(
        provider_name="DeepSeek API",
        model_id="deepseek-flash",
        base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
        api_key_env_var="DEEPSEEK_API_KEY",
        temperature=0.0,
        # System C returns one JSON object for every claim. 2048 tokens truncates it
        # mid-object on this model (completion_tokens hits the cap; json.loads fails).
        max_tokens=8192,
        supports_native_tools=True,
        supports_json_schema=True,
        input_cost_per_1m_usd=0.27,
        output_cost_per_1m_usd=1.10,
    ),
    "qwen3.5-9b-local": ModelEndpointConfig(
        provider_name="Local Ollama / vLLM (OpenAI-Compatible)",
        model_id=os.environ.get("LOCAL_QWEN_MODEL_ID", "qwen3.5:9b"),
        base_url=os.environ.get("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1"),
        api_key_env_var="LOCAL_LLM_API_KEY",
        temperature=0.0,
        max_tokens=2048,
        supports_native_tools=True,
        supports_json_schema=True,
        input_cost_per_1m_usd=0.0,
        output_cost_per_1m_usd=0.0,
    ),
}


def get_model_config(model_key: Optional[str] = None) -> ModelEndpointConfig:
    key = model_key or os.environ.get("SOW_DEFAULT_MODEL", "deepseek-chat")
    if key not in MODEL_REGISTRY:
        raise ValueError(f"Unknown model key '{key}'. Available keys: {list(MODEL_REGISTRY.keys())}")
    return MODEL_REGISTRY[key]
