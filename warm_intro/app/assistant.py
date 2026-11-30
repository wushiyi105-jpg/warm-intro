"""AI 助手：模型只提出待确认字段，正式记录仍走原表单与权限检查。

两种任务：
1. `terms`：把成员自填原文整理成能提供/想找的原话与受控议题标签；
2. `intro`：基于已复核配对的公开议题与双方原话起草措辞，绝不把联系方式发给模型。
"""
from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from warm_intro.domain._base import DomainError
from warm_intro.domain.intro import normalize_tags, one_line, redact_contacts
from warm_intro.ports.model_client import ModelClient, ModelError


class Extraction(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    missing: list[Any] = Field(default_factory=list)
    notes: list[Any] = Field(default_factory=list)


def _missing_text(item: Any) -> str:
    if isinstance(item, dict):
        field = str(item.get("field") or "").strip()
        reason = str(item.get("reason") or "模型未提供").strip()
        return f"{field}：{reason}" if field else reason
    return str(item)


def _proposal(name: str, label: str, value: Any, model_label: str) -> dict[str, Any]:
    return {"field": name, "label": label, "value": value,
            "status": "待确认", "source": model_label or "模型输出"}


def generate_terms_draft(text: str, client: ModelClient, model_label: str = "") -> dict[str, Any]:
    if not text.strip():
        raise ModelError("empty_input", "请先粘贴成员自填的意向原文")
    payload = client.propose_fields(text.strip(), task="terms")
    extraction = Extraction.model_validate(payload)
    allowed = {
        "name": ("姓名", 80),
        "role": ("角色", 80),
        "organization": ("组织", 100),
        "offers_text": ("能提供什么（原话）", 1200),
        "needs_text": ("想找什么（原话）", 1200),
        "offer_tags": ("能提供的议题", 0),
        "need_tags": ("想找的议题", 0),
    }
    fields: dict[str, Any] = {}
    proposals: list[dict[str, Any]] = []
    missing: list[str] = []
    for name, (label, limit) in allowed.items():
        raw = extraction.fields.get(name)
        if raw is None or str(raw).strip() == "":
            missing.append(f"{label}：模型未提供，待确认")
            continue
        value: Any
        if name in ("offer_tags", "need_tags"):
            try:
                value = normalize_tags(raw, label)
            except DomainError as exc:
                missing.append(str(exc))
                continue
        else:
            value = one_line(raw, limit)
        if not value:
            missing.append(f"{label}：模型返回为空，待确认")
            continue
        fields[name] = value
        proposals.append(_proposal(name, label, value, model_label))
    for item in extraction.missing:
        text_item = _missing_text(item)
        if text_item and text_item not in missing:
            missing.append(text_item)
    for note in extraction.notes:
        text_note = str(note).strip()
        if text_note and f"说明：{text_note}" not in missing:
            missing.append(f"说明：{text_note}")
    required = {"offers_text", "needs_text", "offer_tags", "need_tags"}
    ready = required.issubset(fields)
    summary = f"识别 {len(fields)} 个字段；{len(missing)} 项待补。"
    return {
        "task": "terms",
        "fields": fields,
        "field_proposals": proposals,
        "missing": missing,
        "notes": [str(n) for n in extraction.notes],
        "summary": summary,
        "ready": ready,
        "needs_review": True,
        "model_label": model_label,
    }


def generate_intro_draft(context: dict[str, Any], client: ModelClient, model_label: str = "") -> dict[str, Any]:
    """只发公开议题和原话；联系方式字段不在 context 里。"""
    text = json.dumps(context, ensure_ascii=False, indent=2)
    payload = client.propose_fields(text, task="intro")
    extraction = Extraction.model_validate(payload)
    fields: dict[str, str] = {}
    proposals: list[dict[str, str]] = []
    missing: list[str] = []
    subject = one_line(extraction.fields.get("subject"), 180)
    body = str(extraction.fields.get("body") or "").strip()
    if subject:
        subject = redact_contacts(subject)
        fields["subject"] = subject
        proposals.append(_proposal("subject", "草稿主题", subject, model_label))
    else:
        missing.append("草稿主题：模型未提供，可用系统默认主题")
    if body:
        body = redact_contacts(body)[:7000].strip()
        fields["body"] = body
        proposals.append(_proposal("body", "草稿正文（联系方式由系统追加）", body, model_label))
    else:
        missing.append("草稿正文：模型未提供，可回到配对页用模板生成")
    for item in extraction.missing:
        text_item = _missing_text(item)
        if text_item and text_item not in missing:
            missing.append(text_item)
    for note in extraction.notes:
        text_note = str(note).strip()
        if text_note and f"说明：{text_note}" not in missing:
            missing.append(f"说明：{text_note}")
    return {
        "task": "intro",
        "fields": fields,
        "field_proposals": proposals,
        "missing": missing,
        "notes": [str(n) for n in extraction.notes],
        "summary": f"生成 {len(fields)} 个草稿字段；联系方式仍由系统按同意状态追加。",
        "ready": bool(fields.get("body")),
        "needs_review": True,
        "model_label": model_label,
    }


def generate_draft(text: str, client: ModelClient, product_fields: list[dict[str, Any]] | None = None,
                   model_label: str = "") -> dict[str, Any]:
    """兼容旧调用名；新版按任务走 generate_terms_draft。"""
    return generate_terms_draft(text, client, model_label)


__all__ = ["Extraction", "generate_draft", "generate_intro_draft", "generate_terms_draft"]
