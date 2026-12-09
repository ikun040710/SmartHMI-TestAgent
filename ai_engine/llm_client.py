# -*- coding: utf-8 -*-
"""OpenAI-compatible LLM client configured for Zhipu BigModel (with safe offline mock fallback)."""

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
from typing import Callable, Optional, Tuple
from openai import OpenAI


logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://open.bigmodel.cn/api/paas/v4/"
DEFAULT_MODEL = "glm-4-flash"


def load_dotenv(env_path: Path) -> None:
    """Load KEY=VALUE pairs from a .env file into os.environ without overwriting existing vars."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


@dataclass
class LLMConfig:
    """Runtime LLM configuration loaded from environment variables or UI overrides."""

    api_key: str = ""
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    temperature: float = 0.2
    timeout_s: float = 45.0

    @classmethod
    def from_env(cls, project_root: Optional[Path] = None) -> "LLMConfig":
        """Load configuration from optional .env file and process environment."""
        if project_root is not None:
            load_dotenv(project_root / ".env")
        return cls(
            api_key=os.getenv("LLM_API_KEY", "").strip(),
            base_url=(os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL) or DEFAULT_BASE_URL).strip(),
            model=(os.getenv("LLM_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL).strip(),
        )


class LLMClient:
    """Thin wrapper over OpenAI SDK supporting Zhipu BigModel live JSON calls and offline mock."""

    def __init__(self, config: Optional[LLMConfig] = None):
        self.config = config or LLMConfig.from_env(Path(__file__).resolve().parent.parent)

    @property
    def is_live(self) -> bool:
        """Return True when a non-placeholder API key is configured."""
        key = self.config.api_key.strip()
        return bool(key) and not key.lower().startswith("your_")

    @staticmethod
    def _extract_json(raw_text: str) -> dict:
        """Extract JSON object from raw model output (stripping markdown fences if present)."""
        text = raw_text.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
            text = re.sub(r"\s*```$", "", text)

        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            parsed = json.loads(text[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        raise ValueError(f"Model response did not contain a valid JSON object: {raw_text[:200]!r}")

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        fallback_builder: Optional[Callable[[], dict]] = None,
        force_mock: bool = False,
    ) -> Tuple[dict, str]:
        """Request a structured JSON response from LLM, or fall back to deterministic mock."""
        if force_mock or not self.is_live:
            if fallback_builder is None:
                raise RuntimeError("LLM API key not configured and no fallback_builder provided.")
            return fallback_builder(), "mock"

        client = OpenAI(
            api_key=self.config.api_key,
            base_url=self.config.base_url,
            timeout=self.config.timeout_s,
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        try:
            resp = client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                temperature=self.config.temperature,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            # Retry without response_format if the provider endpoint rejects that parameter
            logger.warning("Retrying chat completion without response_format (%s)", exc)
            resp = client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                temperature=self.config.temperature,
            )

        content = resp.choices[0].message.content or ""
        return self._extract_json(content), f"live:{self.config.model}"
