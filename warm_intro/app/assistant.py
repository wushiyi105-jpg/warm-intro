"""AI 助手：模型只提出待确认字段，正式记录仍走原表单与权限检查。

两种任务：
1. `terms`：把成员自填原文整理成能提供/想找的原话与受控议题标签；
2. `intro`：基于已复核配对的公开议题与双方原话起草措辞，绝不把联系方式发给模型。

模型请求前的隐私边界在本模块完成：公开文本先在本机清洗，显式私有段、联系方式、
证件号和银行卡号不会出现在 `propose_fields()` 的 user content 里。Web 层另外提供
发送预览，让用户确认实际要发出的公开文本。
"""
from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field

from warm_intro.domain._base import DomainError
from warm_intro.domain.intro import normalize_tags, one_line, redact_contacts
from warm_intro.ports.model_client import ModelClient, ModelError

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
_BANK_RE = re.compile(r"(?<!\d)\d{16,19}(?!\d)")
_MOBILE_RE = re.compile(r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d(?:[-\s]?\d{4}){2}(?!\d)")
_LANDLINE_RE = re.compile(r"(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)")
_LABELED_CONTACT_RE = re.compile(
    r"(?i)(?:联系方式|手机号?|电话|邮箱|微信|wechat|vx|qq)\s*[:：]\s*[^\s，。；;]+"
)
_WECHAT_RE = re.compile(r"(?i)(?:微信|wechat|vx)\s*(?:号)?\s*[:：]?\s*[A-Za-z][-_A-Za-z0-9]{5,19}")
_QQ_RE = re.compile(r"(?i)(?:qq|扣扣)\s*(?:号)?\s*[:：]?\s*\d{5,12}")
_PRIVATE_LINE_RE = re.compile(
    r"^[\s\-*•]*(?:私有(?:特征|信息|备注)?|仅本机|核验特征|内部(?:备注|信息)?|"
    r"联系方式|手机号?|电话|邮箱|微信|wechat|vx|qq)\s*[:：]",
    re.I,
)

_WITHHELD_ORDER = (
    "显式私有段",
    "仅本机备注",
    "联系方式",
    "邮箱",
    "手机号",
    "座机",
    "证件号",
    "银行卡号",
    "微信号",
    "QQ 号",
)


class Extraction(BaseModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    missing: list[Any] = Field(default_factory=list)
    notes: list[Any] = Field(default_factory=list)


def _add_count(counts: dict[str, int], label: str, amount: int = 1) -> None:
    counts[label] = counts.get(label, 0) + amount


def _merge_counts(target: dict[str, int], source: dict[str, int]) -> None:
    for label, amount in source.items():
        _add_count(target, label, amount)


def _withheld_list(counts: dict[str, int]) -> list[str]:
    return [f"{label} {counts[label]} 处" for label in _WITHHELD_ORDER if counts.get(label)]


def _sanitize_text(value: str) -> tuple[str, dict[str, int]]:
    """清洗一段公开文本，返回清洗后的文本与本机保留项计数。"""
    counts: dict[str, int] = {}
    kept: list[str] = []
    for line in str(value or "").splitlines():
        if _PRIVATE_LINE_RE.match(line.strip()):
            _add_count(counts, "显式私有段")
            continue
        kept.append(line)

    cleaned = "\n".join(kept)

    def replace(pattern: re.Pattern[str], label: str) -> None:
        nonlocal cleaned

        def repl(_match: re.Match[str]) -> str:
            _add_count(counts, label)
            return f"[已隐去{label}]"

        cleaned = pattern.sub(repl, cleaned)

    replace(_LABELED_CONTACT_RE, "联系方式")
    replace(_EMAIL_RE, "邮箱")
    replace(_ID_RE, "证件号")
    replace(_BANK_RE, "银行卡号")
    replace(_MOBILE_RE, "手机号")
    replace(_LANDLINE_RE, "座机")
    replace(_WECHAT_RE, "微信号")
    replace(_QQ_RE, "QQ 号")
    return cleaned.strip(), counts


def _sanitize_obj(value: Any, counts: dict[str, int]) -> Any:
    if isinstance(value, str):
        cleaned, found = _sanitize_text(value)
        _merge_counts(counts, found)
        return cleaned
    if isinstance(value, list):
        return [_sanitize_obj(item, counts) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize_obj(item, counts) for key, item in value.items()}
    return value


def prepare_terms_input(text: str, private_text: str = "", contact_text: str = "") -> dict[str, Any]:
    """terms 任务的实际请求内容：只含本机清洗后的公开原文。"""
    public_text, counts = _sanitize_text(text)
    if private_text.strip():
        _add_count(counts, "仅本机备注")
    if contact_text.strip():
        _add_count(counts, "联系方式")
    if not public_text:
        raise ModelError("empty_input", "公开原文为空；私有备注和联系方式只留在本机，不会发给模型")
    return {
        "task": "terms",
        "public_text": public_text,
        "payload": f"TASK=terms\n\n{public_text}",
        "withheld": _withheld_list(counts),
    }


def prepare_intro_input(context: dict[str, Any], supplement: str = "") -> dict[str, Any]:
    """intro 任务的实际请求内容：递归清洗上下文，联系方式不会进入 payload。"""
    counts: dict[str, int] = {}
    cleaned = _sanitize_obj(context, counts)
    public_supplement, found = _sanitize_text(supplement or "")
    _merge_counts(counts, found)
    if public_supplement:
        cleaned["supplement"] = public_supplement
    payload = f"TASK=intro\n\n{json.dumps(cleaned, ensure_ascii=False, indent=2)}"
    return {
        "task": "intro",
        "context": cleaned,
        "public_text": public_supplement,
        "payload": payload,
        "withheld": _withheld_list(counts),
    }


def _missing_text(item: Any) -> str:
    if isinstance(item, dict):
        field = str(item.get("field") or "").strip()
        reason = str(item.get("reason") or "模型未提供").strip()
        return f"{field}：{reason}" if field else reason
    return str(item)


def _proposal(name: str, label: str, value: Any, model_label: str) -> dict[str, Any]:
    return {"field": name, "label": label, "value": value,
            "status": "待确认", "source": model_label or "模型输出"}


def generate_terms_draft(text: str, client: ModelClient, model_label: str = "",
                         private_text: str = "", contact_text: str = "") -> dict[str, Any]:
    prepared = prepare_terms_input(text, private_text, contact_text)
    payload = client.propose_fields(prepared["public_text"], task="terms")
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
        "sent_text": prepared["public_text"],
        "withheld": prepared["withheld"],
    }


def generate_intro_draft(context: dict[str, Any], client: ModelClient, model_label: str = "",
                         supplement: str = "") -> dict[str, Any]:
    """只发公开议题、公开原话和清洗后的公开补充；联系方式字段不在 context 里。"""
    prepared = prepare_intro_input(context, supplement)
    sent_text = json.dumps(prepared["context"], ensure_ascii=False, indent=2)
    payload = client.propose_fields(sent_text, task="intro")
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
        "sent_text": sent_text,
        "withheld": prepared["withheld"],
    }


def generate_draft(text: str, client: ModelClient, product_fields: list[dict[str, Any]] | None = None,
                   model_label: str = "") -> dict[str, Any]:
    """兼容旧调用名；新版按任务走 generate_terms_draft。"""
    return generate_terms_draft(text, client, model_label)


__all__ = [
    "Extraction",
    "generate_draft",
    "generate_intro_draft",
    "generate_terms_draft",
    "prepare_intro_input",
    "prepare_terms_input",
]
