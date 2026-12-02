"""OpenAI 兼容模型适配器。Key 只在内存中使用，不写日志、不进页面。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx

from warm_intro.ports.model_client import ModelError

ROOT = Path(__file__).resolve().parents[2]
TIMEOUT = float(os.getenv("WARM_INTRO_AI_TIMEOUT", "20"))
PROMPTS = ROOT / "prompts"


class OpenAICompatibleClient:
    def __init__(self, base_url: str, model: str, api_key: str, prompt_path: Path | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.prompt_path = prompt_path or (PROMPTS / "warm-intro_extract.md")

    def _prompt(self) -> str:
        try:
            return self.prompt_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ModelError("prompt_missing", "字段提示词文件缺失：prompts/warm-intro_extract.md") from exc

    def _read_prompt(self, name: str) -> str:
        path = PROMPTS / name
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ModelError("prompt_missing", f"提示词文件缺失：prompts/{name}") from exc

    def _request(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "messages": messages, "temperature": 0},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ModelError("timeout", f"模型请求超过 {TIMEOUT:g} 秒") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in (401, 403):
                message = "Key 无效或没有权限"
            elif status == 429:
                message = "模型接口限流，请稍后再试"
            else:
                message = f"模型接口返回 HTTP {status}"
            raise ModelError("http", message) from exc
        except httpx.HTTPError as exc:
            raise ModelError("network", "无法连接模型接口；请检查 Base URL 和网络") from exc
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelError("protocol", "模型返回不是 OpenAI 兼容格式") from exc
        if not isinstance(content, str) or not content.strip():
            raise ModelError("empty", "模型没有返回字段内容")
        return {"content": content}

    def _request_json(self, prompt_name: str, user: str, schema: str) -> dict[str, Any]:
        result = self._request(
            [
                {"role": "system", "content": self._read_prompt(prompt_name)},
                {"role": "user", "content": user},
            ]
        )
        content = result["content"].strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[4:].lstrip()
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ModelError("json", f"模型返回不是合法 JSON；{schema}") from exc
        if not isinstance(parsed, dict):
            raise ModelError("schema", f"模型返回缺少对象；{schema}")
        return parsed

    def propose_fields(self, text: str, task: str = "terms") -> dict[str, Any]:
        result = self._request(
            [
                {"role": "system", "content": self._prompt()},
                {"role": "user", "content": f"TASK={task}\n\n{text}"},
            ]
        )
        content = result["content"].strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[4:].lstrip()
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ModelError("json", "模型返回不是合法 JSON；请重试或手动填写") from exc
        if not isinstance(parsed, dict) or not isinstance(parsed.get("fields", {}), dict):
            raise ModelError("schema", "模型返回缺少 fields 对象")
        return parsed

    def plan_trace(self, context: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
        user = f"CONTEXT={json.dumps(context, ensure_ascii=False)}\nTRACE={json.dumps(history, ensure_ascii=False)}"
        return self._request_json("warm-intro_plan.md", user, '需要 {"action", "tool", "reason"}')

    def judge_trace(self, context: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
        user = f"CONTEXT={json.dumps(context, ensure_ascii=False)}\nTRACE={json.dumps(history, ensure_ascii=False)}"
        return self._request_json("warm-intro_judge.md", user, '需要 {"level", "type", "reason", "sources", "open"}')

    def explain_trace(
        self,
        context: dict[str, Any],
        history: list[dict[str, Any]],
        judgment: dict[str, Any],
    ) -> dict[str, Any]:
        user = (
            f"CONTEXT={json.dumps(context, ensure_ascii=False)}\n"
            f"TRACE={json.dumps(history, ensure_ascii=False)}\n"
            f"JUDGMENT={json.dumps(judgment, ensure_ascii=False)}"
        )
        return self._request_json("warm-intro_explain.md", user, '需要 {"title", "points", "plain", "sources"}')

    def generate_memo(
        self,
        context: dict[str, Any],
        history: list[dict[str, Any]],
        judgment: dict[str, Any],
        explanation: dict[str, Any],
    ) -> dict[str, Any]:
        user = (
            f"CONTEXT={json.dumps(context, ensure_ascii=False)}\n"
            f"TRACE={json.dumps(history, ensure_ascii=False)}\n"
            f"JUDGMENT={json.dumps(judgment, ensure_ascii=False)}\n"
            f"EXPLANATION={json.dumps(explanation, ensure_ascii=False)}"
        )
        return self._request_json("warm-intro_generate.md", user, '需要 {"sections", "draft"}')

    def test_connection(self) -> None:
        self._request([{"role": "user", "content": "只回复 ok"}])


__all__ = ["OpenAICompatibleClient"]
