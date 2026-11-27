from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from src.llm_config import ModelEndpointConfig, get_model_config


@dataclass
class LLMCallMetrics:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_seconds: float = 0.0
    estimated_cost_usd: float = 0.0


class OpenAICompatibleClient:
    """Zero-dependency OpenAI-compatible chat client for DeepSeek API and local Qwen (Ollama/vLLM)."""

    def __init__(self, config: Optional[ModelEndpointConfig] = None) -> None:
        self.config = config or get_model_config()

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: Optional[float] = None,
    ) -> tuple[Dict[str, Any], LLMCallMetrics]:
        content, metrics = self.chat_messages(
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            temperature=temperature,
        )
        return self._extract_json_object(content), metrics

    def chat_messages(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        num_ctx: int = 8192,
    ) -> tuple[str, LLMCallMetrics]:
        """Multi-turn chat (used by the agent loop). Returns the raw reply text and usage metrics."""
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        temp = self.config.temperature if temperature is None else temperature

        is_local = "localhost" in url or "127.0.0.1" in url

        payload: Dict[str, Any] = {
            "model": self.config.model_id,
            "messages": messages,
            "temperature": temp,
            "max_tokens": self.config.max_tokens,
        }
        if is_local:
            # Use Ollama native /api/chat so `think: false` disables slow reasoning chains
            native_url = url.replace("/v1/chat/completions", "/api/chat")
            payload = {
                "model": self.config.model_id,
                "messages": messages,
                "stream": False,
                "think": False,
                "format": "json",
                "options": {
                    "temperature": temp,
                    "num_predict": self.config.max_tokens,
                    "num_ctx": num_ctx,
                },
            }
            url = native_url
        elif self.config.supports_json_schema:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.get_api_key()}",
        }

        t0 = time.perf_counter()
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=1800) as resp:
                raw_body = resp.read().decode("utf-8")
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Failed to connect to LLM endpoint '{url}' (model='{self.config.model_id}'). "
                f"Ensure your API key or local Ollama/vLLM server is running. Underlying error: {exc}"
            ) from exc

        latency = time.perf_counter() - t0
        body = json.loads(raw_body)
        if "choices" in body:
            content = body["choices"][0]["message"]["content"]
            usage = body.get("usage", {})
            p_tok = int(usage.get("prompt_tokens", 0))
            c_tok = int(usage.get("completion_tokens", 0))
            tot_tok = int(usage.get("total_tokens", p_tok + c_tok))
        else:
            # Native Ollama /api/chat format
            content = body.get("message", {}).get("content", "{}")
            p_tok = int(body.get("prompt_eval_count", 0))
            c_tok = int(body.get("eval_count", 0))
            tot_tok = p_tok + c_tok
        cost = (
            (p_tok / 1_000_000.0) * self.config.input_cost_per_1m_usd
            + (c_tok / 1_000_000.0) * self.config.output_cost_per_1m_usd
        )

        metrics = LLMCallMetrics(
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=tot_tok,
            latency_seconds=round(latency, 3),
            estimated_cost_usd=round(cost, 6),
        )
        return content, metrics

    @staticmethod
    def _extract_json_object(text: str) -> Dict[str, Any]:
        cleaned = text.strip()
        # Strip <think>...</think> blocks if using reasoning models like DeepSeek-R1 or Qwen3 thinking mode
        cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end >= start:
            return json.loads(cleaned[start : end + 1])
        return json.loads(cleaned)
