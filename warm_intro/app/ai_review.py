"""AI 引荐配对复核：判断、解释、处置备忘录，以及读取工具结果的有限规划。

模型只读应用层整理过的配对、双方公开意向、意愿记录和引荐状态。
邮箱、电话、掩码联系方式不进模型；能否生成引荐稿由领域规则判定，
工具不接受任意成员编号、文件路径、SQL 或网络地址。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError

from warm_intro.ports.model_client import ModelClient, ModelError

MAX_STEPS = 5
MAX_TEXT = 6000
LIMITS = (
    "只核对本次配对的双方公开意向、共同议题、意愿记录和引荐状态；"
    "不读取邮箱、电话等联系方式，不核验成员身份真伪，也不补登未录入的口头意向。"
)
ALLOWED_TOOLS = {
    "match_context": "读取配对状态、共同议题、双方公开意向、意愿记录和统计；无参数。",
    "pending_consents": "读取尚未回应意愿的一方；无参数。",
    "member_context": "读取一方成员的公开身份、提供与需求标签和原话；参数只能是本次配对中的成员编号。",
    "intro_basis": "按领域规则汇总生成引荐稿的前置条件、阻断原因和联系方式解锁条件；无参数。",
}


class ReviewError(ValueError):
    """用户可读的复核失败；页面保留原配对并给重试/手工处理入口。"""


class Citation(BaseModel):
    source: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=160)
    value: str = Field(default="", max_length=240)


class Judgment(BaseModel):
    severity: Literal["none", "low", "medium", "high"]
    categories: list[str] = Field(default_factory=list, max_length=8)
    rationale: str = Field(min_length=1, max_length=2000)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainties: list[str] = Field(default_factory=list, max_length=8)


class Explanation(BaseModel):
    summary: str = Field(min_length=1, max_length=2000)
    points: list[str] = Field(default_factory=list, max_length=8)
    citations: list[Citation] = Field(default_factory=list, max_length=12)
    uncertainty: str = Field(default="", max_length=600)


class Memo(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=MAX_TEXT)
    citations: list[Citation] = Field(default_factory=list, max_length=12)


class PlanDecision(BaseModel):
    action: str = Field(min_length=1, max_length=40)
    args: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(default="", max_length=600)


def _text(value: Any, limit: int = 240) -> str:
    return str(value if value is not None else "")[:limit]


def _public_member(member: dict[str, Any], terms: dict[str, Any]) -> dict[str, Any]:
    return {
        "member_id": _text(member.get("id"), 24),
        "name": _text(member.get("name"), 80),
        "role": _text(member.get("role"), 40),
        "organization": _text(member.get("organization"), 60),
        "status": _text(member.get("status"), 20),
        "offer_tags": [str(item) for item in terms.get("offer_tags", [])],
        "need_tags": [str(item) for item in terms.get("need_tags", [])],
        "offers_text": _text(terms.get("offers_text"), 240),
        "needs_text": _text(terms.get("needs_text"), 240),
    }


def build_context(card: dict[str, Any]) -> dict[str, Any]:
    """只发送复核所需的公开业务字段；邮箱、电话、掩码联系方式不进模型。"""
    a = _public_member(card.get("a") or {}, card.get("ta") or {})
    b = _public_member(card.get("b") or {}, card.get("tb") or {})
    members = [a, b]
    consents = [
        {
            "member_id": _text(row.get("member_id"), 24),
            "status": _text(row.get("status"), 20),
            "note": _text(row.get("note"), 300),
            "updated_at": _text(row.get("updated_at"), 24),
        }
        for row in card.get("consents", [])
    ]
    yes = [row for row in consents if row["status"] == "yes"]
    pending = [row for row in consents if row["status"] == "pending"]
    closed = [row for row in consents if row["status"] in ("no", "withdrawn")]
    counts = {
        "yes": len(yes),
        "pending": len(pending),
        "closed": len(closed),
        "total": len(consents),
    }
    state = _text(card.get("state"), 20)
    metrics = [
        {"label": "双方同意", "value": str(counts["yes"])},
        {"label": "待回应", "value": str(counts["pending"])},
        {"label": "拒绝或撤回", "value": str(counts["closed"])},
        {"label": "配对状态", "value": _text(card.get("state_label"), 20)},
    ]
    return {
        "match_id": _text(card.get("id"), 40),
        "match": {
            "id": _text(card.get("id"), 24),
            "state": state,
            "state_label": _text(card.get("state_label"), 20),
            "status": _text(card.get("status"), 20),
            "shared_topics": [str(item) for item in card.get("shared_topics", [])],
            "rationale": [str(item) for item in card.get("rationale", [])],
            "review_note": _text(card.get("review_note"), 300),
            "request_id": _text(card.get("request_id"), 24),
            "contacts_unlocked": bool(card.get("contacts_unlocked")),
        },
        "members": members,
        "consents": consents,
        "pending": pending,
        "closed": closed,
        "metrics": metrics,
        "counts": counts,
        "allowed_tools": ALLOWED_TOOLS,
        "limits": LIMITS,
    }


def _tool_match_context(context: dict[str, Any]) -> dict[str, Any]:
    match = context["match"]
    counts = context["counts"]
    return {
        "match": match,
        "members": context["members"],
        "consents": context["consents"],
        "counts": counts,
        "metrics": context["metrics"],
        "quick_summary": (
            f"配对 {match['id']}（{match['state_label']}）；共同议题："
            f"{', '.join(match['shared_topics']) or '无'}；{counts['yes']} 方同意，"
            f"{counts['pending']} 方待回应，{counts['closed']} 方拒绝或撤回。"
        ),
    }


def _tool_pending_consents(context: dict[str, Any]) -> dict[str, Any]:
    pending = context["pending"]
    return {
        "pending": pending,
        "count": len(pending),
        "summary": f"{len(pending)} 一方尚未回应意愿。" if pending else "双方都已给出意愿。",
    }


def _tool_member_context(context: dict[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    if set(args) - {"member_id"}:
        raise ReviewError("member_context 只接受 member_id 参数")
    member_id = _text(args.get("member_id"), 60).strip()
    if not member_id:
        raise ReviewError("member_context 需要本次配对中的成员编号")
    member = next((row for row in context["members"] if row["member_id"] == member_id), None)
    if member is None:
        raise ReviewError("该成员不在本次配对中，不能读取任意成员")
    consents = [row for row in context["consents"] if row["member_id"] == member_id]
    return {
        **member,
        "consent": consents[0] if consents else None,
        "summary": (
            f"{member['name']}（{member['role']} · {member['organization']}）；"
            f"提供：{', '.join(member['offer_tags']) or '未填'}；"
            f"需求：{', '.join(member['need_tags']) or '未填'}。"
        ),
    }


def _tool_intro_basis(context: dict[str, Any]) -> dict[str, Any]:
    counts = context["counts"]
    state = context["match"]["state"]
    actions: list[str] = []
    if counts["closed"]:
        actions.append("已有一方拒绝或撤回，配对不能再生成引荐稿，联系方式保持不可见。")
    if counts["pending"]:
        actions.append("待回应一方先取得明确意愿；双方都同意前不要交换联系方式。")
    if counts["closed"] == 0 and counts["pending"] == 0:
        actions.append("双方已同意；仍需确认条款有效、配对未关闭后才能生成含联系方式的草稿。")
    can_intro = counts["closed"] == 0 and counts["pending"] == 0 and state in ("ready", "drafted")
    return {
        "can_generate_draft": can_intro,
        "yes_count": counts["yes"],
        "pending_count": counts["pending"],
        "closed_count": counts["closed"],
        "actions": actions,
        "limits": LIMITS,
        "summary": (
            f"还有 {counts['pending']} 方待回应、{counts['closed']} 方拒绝或撤回；不能直接生成引荐稿。"
            if counts["pending"] or counts["closed"]
            else "双方已同意；可进入引荐稿生成前置条件复核。"
        ),
        "note": "能否生成草稿、联系方式是否解锁由领域规则按意愿和状态计算；模型只解释和起草建议。",
    }


def execute_tool(name: str, args: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    if name not in ALLOWED_TOOLS:
        raise ReviewError(f"未登记的工具：{name}")
    if not isinstance(args, dict):
        raise ReviewError("工具参数必须是对象")
    if name != "member_context" and args:
        raise ReviewError(f"{name} 不接受参数")
    if name == "match_context":
        return _tool_match_context(context)
    if name == "pending_consents":
        return _tool_pending_consents(context)
    if name == "member_context":
        return _tool_member_context(context, args)
    if name == "intro_basis":
        return _tool_intro_basis(context)
    raise ReviewError(f"未登记的工具：{name}")


def _resolve_source(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    source: str,
) -> tuple[str, str] | None:
    source = source.strip()
    if source == "summary":
        return "配对摘要", context["match"]["state_label"]
    if source.startswith("metric:"):
        label = source.split(":", 1)[1]
        metric = next((item for item in context["metrics"] if item["label"] == label), None)
        if metric is None:
            return None
        return f"指标 · {label}", metric["value"]
    if source.startswith("member:"):
        rest = source.split(":", 1)[1]
        if "." not in rest:
            return None
        member_id, field = rest.split(".", 1)
        member = next((row for row in context["members"] if row["member_id"] == member_id), None)
        if member is None or field not in member:
            return None
        return f"成员 {member['name']} · {field}", str(member[field])
    if source.startswith("consent:"):
        rest = source.split(":", 1)[1]
        if "." not in rest:
            return None
        member_id, field = rest.split(".", 1)
        consent = next((row for row in context["consents"] if row["member_id"] == member_id), None)
        if consent is None or field not in consent:
            return None
        return f"意愿 {member_id} · {field}", str(consent[field])
    if source.startswith("tool:"):
        try:
            step_no = int(source.split(":", 1)[1])
        except ValueError:
            return None
        step = next((item for item in history if int(item.get("step", 0)) == step_no), None)
        if step is None or step.get("error"):
            return None
        return f"工具 {step['tool']} 第 {step_no} 步", str(step.get("summary") or "")[:200]
    return None


def _normalize_citations(
    context: dict[str, Any],
    history: list[dict[str, Any]],
    raw: list[Citation],
) -> tuple[list[dict[str, str]], list[str]]:
    citations: list[dict[str, str]] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for citation in raw:
        source = citation.source.strip()
        if not source or source in seen:
            continue
        resolved = _resolve_source(context, history, source)
        if resolved is None:
            dropped.append(source)
            continue
        label, value = resolved
        citations.append({"source": source, "label": label, "value": value})
        seen.add(source)
    return citations, dropped


SEVERITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}


def _floor_severity(context: dict[str, Any]) -> str:
    counts = context["counts"]
    state = context["match"]["state"]
    if counts["closed"] or state in ("declined", "withdrawn"):
        return "high"
    if counts["pending"] or state in ("proposed", "reviewed"):
        return "medium"
    return "none"


def _parse_judgment(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        judgment = Judgment.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型判断字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, judgment.citations)
    counts = context["counts"]
    floor = _floor_severity(context)
    severity: str = judgment.severity
    if SEVERITY_RANK[severity] < SEVERITY_RANK[floor]:
        severity = floor
    uncertainties = [str(item)[:400] for item in judgment.uncertainties] + [f"来源未定位：{item}" for item in dropped]
    if counts["closed"]:
        note = f"已有 {counts['closed']} 方拒绝或撤回，配对不能进入引荐交割"
        if not any("拒绝" in item or "撤回" in item for item in uncertainties):
            uncertainties.append(note)
    if counts["pending"]:
        note = f"还有 {counts['pending']} 方待回应，意愿未齐前不要交换联系方式"
        if not any("待回应" in item or "意愿" in item for item in uncertainties):
            uncertainties.append(note)
    if not any("联系方式" in item or "身份" in item or "口头意向" in item for item in uncertainties):
        uncertainties.append(LIMITS)
    return {
        "severity": severity,
        "categories": [str(item)[:60] for item in judgment.categories],
        "rationale": judgment.rationale,
        "citations": citations,
        "uncertainties": uncertainties,
    }


def _parse_explanation(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        explanation = Explanation.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型解释字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, explanation.citations)
    counts = context["counts"]
    fact = (
        f"领域层结果：配对 {context['match']['state_label']}；{counts['yes']} 方同意，"
        f"{counts['pending']} 方待回应，{counts['closed']} 方拒绝或撤回。"
    )
    points = [fact] + [str(item)[:500] for item in explanation.points]
    uncertainty = explanation.uncertainty
    if dropped:
        uncertainty = (uncertainty + "；" if uncertainty else "") + f"来源未定位：{', '.join(dropped)}"
    if not uncertainty:
        uncertainty = LIMITS
    return {
        "summary": explanation.summary,
        "points": points,
        "citations": citations,
        "uncertainty": uncertainty,
    }


def _parse_memo(
    payload: dict[str, Any],
    context: dict[str, Any],
    history: list[dict[str, Any]],
) -> dict[str, Any]:
    try:
        memo = Memo.model_validate(payload)
    except ValidationError as exc:
        raise ReviewError(f"模型生成字段不符合约定：{exc.errors()[0].get('msg', '校验失败')}") from None
    citations, dropped = _normalize_citations(context, history, memo.citations)
    body = memo.body.strip()
    if not body:
        raise ReviewError("模型没有生成可保存的引荐处置备忘录")
    counts = context["counts"]
    pending_notice = ""
    if counts["closed"]:
        pending_notice = f"待核实：{counts['closed']} 方拒绝或撤回；未重新取得双方同意前不要生成引荐稿或交换联系方式。"
    elif counts["pending"]:
        pending_notice = f"待核实：{counts['pending']} 方待回应；意愿未齐前不要交换联系方式。"
    if pending_notice and pending_notice not in body:
        body = (body[: MAX_TEXT - len(pending_notice) - 2].rstrip() + "\n\n" + pending_notice).strip()
    boundary = f"复核边界：{LIMITS}"
    if boundary not in body:
        body = (body[: MAX_TEXT - len(boundary) - 2].rstrip() + "\n\n" + boundary).strip()
    return {
        "title": memo.title,
        "body": body,
        "citations": citations,
        "dropped_sources": dropped,
        "pending_notice": pending_notice,
        "saved_at": "",
        "edited_at": "",
    }


def run_review(
    card: dict[str, Any], client: ModelClient, model_label: str = "", tool_executor: Callable[..., Any] | None = None
) -> dict[str, Any]:
    tool_call = tool_executor or execute_tool

    context = build_context(card)
    first = tool_call("match_context", {}, context)
    history: list[dict[str, Any]] = [
        {
            "step": 1,
            "tool": "match_context",
            "args": {},
            "summary": first["quick_summary"],
            "result": first,
        }
    ]
    stop_reason = "step_limit"
    for step_no in range(2, MAX_STEPS + 1):
        try:
            raw = client.plan_trace(context, history)
            decision = PlanDecision.model_validate(raw)
        except ModelError:
            raise
        except ValidationError:
            stop_reason = "invalid_action"
            break
        if decision.action == "finish":
            stop_reason = "finished"
            history.append(
                {
                    "step": step_no,
                    "tool": "finish",
                    "args": {},
                    "summary": decision.reason or "模型判断资料已足够，结束规划",
                    "result": {},
                }
            )
            break
        key = (decision.action, json.dumps(decision.args, ensure_ascii=False, sort_keys=True))
        if any(
            item["tool"] == decision.action
            and json.dumps(item.get("args", {}), ensure_ascii=False, sort_keys=True) == key[1]
            for item in history
        ):
            stop_reason = "duplicate_action"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": "重复调用同一工具和参数，已停止",
                    "summary": "重复动作，已停止",
                }
            )
            break
        try:
            tool_result = tool_call(decision.action, decision.args, context)
        except ReviewError as exc:
            stop_reason = "tool_error"
            history.append(
                {
                    "step": step_no,
                    "tool": decision.action,
                    "args": decision.args,
                    "error": str(exc),
                    "summary": f"工具失败：{exc}",
                }
            )
            continue
        history.append(
            {
                "step": step_no,
                "tool": decision.action,
                "args": decision.args,
                "summary": str(tool_result.get("summary") or "工具返回结果"),
                "result": tool_result,
            }
        )
        stop_reason = "max_steps"
    if stop_reason == "step_limit":
        stop_reason = "max_steps"

    judgment = _parse_judgment(client.judge_trace(context, history), context, history)
    explanation = _parse_explanation(client.explain_trace(context, history, judgment), context, history)
    memo = _parse_memo(client.generate_memo(context, history, judgment, explanation), context, history)
    severity_label = {
        "none": "无风险",
        "low": "低风险",
        "medium": "中风险",
        "high": "高风险",
    }.get(judgment["severity"], judgment["severity"])
    counts = context["counts"]
    return {
        "mode": "intro-review",
        "source_match_id": context["match_id"],
        "match": context["match"],
        "title": f"引荐配对复核 · {context['match']['id']}",
        "status": context["match"]["state"],
        "revision": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "model_label": model_label,
        "sent_scope": {
            "fields": "配对状态/共同议题/双方公开意向与标签/意愿记录/工具返回",
            "excluded": "邮箱、电话、掩码联系方式、模型 Key、设置和原始表单",
        },
        "judgment": judgment,
        "explanation": explanation,
        "memo": memo,
        "tool_trace": history,
        "stop_reason": stop_reason,
        "severity_label": severity_label,
        "counts": counts,
        "summary": f"{severity_label} · {judgment['rationale'][:80]}",
    }


def review_markdown(review: dict[str, Any]) -> str:
    result = review.get("result") or {}
    memo = result.get("memo") or {}
    judgment = result.get("judgment") or {}
    explanation = result.get("explanation") or {}
    lines = [
        f"# {memo.get('title', '引荐处置备忘录')}",
        "",
        f"- 配对编号：{result.get('source_match_id', '')}",
        f"- 判断：{result.get('severity_label', '')}",
        f"- 配对状态：{result.get('status', '')}",
        "",
        "## 判断",
        "",
        str(judgment.get("rationale", "")),
        "",
    ]
    for item in judgment.get("uncertainties", []):
        lines.append(f"- 待核实：{item}")
    lines += ["", "### 判断引用", ""]
    for item in judgment.get("citations", []):
        lines.append(f"- `{item['source']}` · {item['label']}：{item['value']}")
    lines += ["", "## 解释", "", str(explanation.get("summary", "")), ""]
    for item in explanation.get("points", []):
        lines.append(f"- {item}")
    if explanation.get("uncertainty"):
        lines += ["", f"待核实：{explanation['uncertainty']}"]
    lines += ["", "## 工具轨迹", "", "| 步 | 工具 | 返回摘要 | 错误 |", "| --- | --- | --- | --- |"]
    for step in result.get("tool_trace", []):
        lines.append(
            f"| {step.get('step', '')} | `{step.get('tool', '')}` | "
            f"{str(step.get('summary', '')).replace('|', '/')} | {str(step.get('error', '') or '').replace('|', '/')} |"
        )
    lines += ["", "## 引荐处置备忘录", "", str(memo.get("body", "")), ""]
    if memo.get("edited_at"):
        lines.append(f"最后编辑：{memo['edited_at']}")
    return "\n".join(lines).rstrip() + "\n"


__all__ = [
    "ALLOWED_TOOLS",
    "Citation",
    "Explanation",
    "Judgment",
    "Memo",
    "PlanDecision",
    "ReviewError",
    "build_context",
    "execute_tool",
    "review_markdown",
    "run_review",
]
