"""Local OpenAI-compatible test double for Warm Intro v0.1.4 evidence only.

It is NOT a language model. It exercises the real HTTP adapter, tool planning,
judgment, explanation, memo save and revision-conflict paths without a key.
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _load_block(user: str, marker: str) -> object:
    pos = user.find(marker)
    if pos < 0:
        return None
    text = user[pos + len(marker) :]
    try:
        payload, _ = json.JSONDecoder().raw_decode(text)
        return payload
    except json.JSONDecodeError:
        return None


def _load_context(user: str) -> dict:
    payload = _load_block(user, "CONTEXT=")
    return payload if isinstance(payload, dict) else {}


def _load_trace(user: str) -> list:
    payload = _load_block(user, "TRACE=")
    return payload if isinstance(payload, list) else []


def _review_response(system: str, user: str) -> dict | None:
    context = _load_context(user)
    counts = context.get("counts") or {}

    if "Warm Intro 复核规划" in system:
        history = _load_trace(user)
        tools = [step.get("tool") for step in history]
        if "pending_consents" not in tools and counts.get("pending", 0):
            action, args = "pending_consents", {}
        elif "member_context" not in tools and context.get("members"):
            first = context["members"][0]
            action, args = "member_context", {"member_id": first["member_id"]}
        elif "intro_basis" not in tools:
            action, args = "intro_basis", {}
        else:
            action, args = "finish", {}
        return {"action": action, "args": args, "reason": "根据上一步真实返回继续"}

    if "Warm Intro 复核判断" in system:
        severity = "high" if counts.get("closed") else "medium" if counts.get("pending") else "none"
        first = (context.get("members") or [{}])[0]
        return {
            "severity": severity,
            "categories": [
                "意愿待回应" if counts.get("pending") else "拒绝或撤回" if counts.get("closed") else "配对内"
            ],
            "rationale": (
                f"双方同意 {counts.get('yes', 0)}，待回应 {counts.get('pending', 0)}，"
                f"拒绝或撤回 {counts.get('closed', 0)}；"
                + (
                    "意愿未齐或已有一方关闭，未重新取得双方同意前不要交换联系方式。"
                    if counts.get("pending", 0) or counts.get("closed", 0)
                    else "双方已同意，可进入引荐稿前置条件复核。"
                )
            ),
            "citations": [
                {"source": "summary", "label": "配对摘要", "value": context.get("match", {}).get("state_label", "")},
                {"source": "metric:待回应", "label": "待回应", "value": str(counts.get("pending", 0))},
                {
                    "source": f"member:{first.get('member_id', '')}.name",
                    "label": "成员公开身份",
                },
                {"source": "tool:2", "label": "待回应一方工具"},
            ],
            "uncertainties": ["双方意愿是否最终以当面/书面确认为准"],
        }

    if "Warm Intro 复核解释" in system:
        return {
            "summary": "配对状态由领域层按公开意向与意愿记录计算；待回应一方先取得明确意愿，关闭配对不再出稿。",
            "points": [
                f"同意 {counts.get('yes', 0)}，待回应 {counts.get('pending', 0)}，拒绝或撤回 {counts.get('closed', 0)}。",
                "引荐前先补齐意愿；双方同意且条款有效后才可生成含联系方式的草稿。",
            ],
            "citations": [
                {"source": "summary", "label": "配对摘要", "value": context.get("match", {}).get("state_label", "")}
            ],
            "uncertainty": "",
        }

    if "Warm Intro 处置备忘录生成" in system:
        return {
            "title": "引荐处置备忘录（草稿）",
            "body": (
                f"一、当前配对状态：同意 {counts.get('yes', 0)}，待回应 {counts.get('pending', 0)}，"
                f"拒绝或撤回 {counts.get('closed', 0)}。\n"
                "二、交割前必须先处理：待回应一方由同事再次征询；拒绝或撤回一方保留记录，不再出稿。\n"
                "三、交接给下一班同事：跟进未明确意愿的一方，双方同意后再走引荐稿生成。\n"
                "四、边界：只核对本次已登记的公开意向与意愿记录，不判断成员身份真伪。"
            ),
            "citations": [{"source": "metric:待回应", "label": "待回应"}],
        }
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "WarmIntroLocalStub/0.0"
    log_path: Path | None = None

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
            messages = payload.get("messages") or []
            system = next((m.get("content", "") for m in messages if m.get("role") == "system"), "")
            user = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
        except (json.JSONDecodeError, AttributeError):
            self.send_error(400, "bad json")
            return
        if "只回复 ok" in user:
            content = "ok"
        else:
            review = _review_response(system, user)
            content = json.dumps(
                review if review is not None else {"fields": {}, "missing": [], "notes": []},
                ensure_ascii=False,
            )
        body = json.dumps({"choices": [{"message": {"content": content}}]}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        if self.log_path:
            with self.log_path.open("a", encoding="utf-8") as out:
                out.write(json.dumps({"user": user, "returned": json.loads(content)}, ensure_ascii=False) + "\n")

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--log", default="")
    args = parser.parse_args()
    Handler.log_path = Path(args.log) if args.log else None
    if Handler.log_path:
        Handler.log_path.parent.mkdir(parents=True, exist_ok=True)
        Handler.log_path.write_text("", encoding="utf-8")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
