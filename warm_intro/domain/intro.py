"""引荐领域规则：共同议题、双方意愿、联系方式解锁与草稿措辞。

这个模块不碰数据库和 Web。成员、意向、配对、同意和草稿都作为普通字典传入，
方便 Web、CLI 和测试复用同一套判断。模型只能提出候选字段，不能绕过这里的
双方同意检查和联系方式白名单。
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from ._base import DomainError

TOPIC_VOCAB = (
    "品牌设计",
    "包装视觉",
    "活动场地",
    "场地布置",
    "产品摄影",
    "活动跟拍",
    "品牌文案",
    "品牌故事",
    "插画",
    "视觉设计",
    "印刷",
    "展陈",
    "社群运营",
    "活动策划",
    "翻译",
    "本地化",
)

CONSENT_LABELS = {
    "pending": "待回应",
    "yes": "已同意",
    "no": "已拒绝",
    "withdrawn": "已撤回",
}

STATE_LABELS = {
    "proposed": "待复核",
    "reviewed": "待征询",
    "ready": "可生成草稿",
    "drafted": "已生成草稿",
    "declined": "已拒绝",
    "withdrawn": "已撤回",
}

STATE_TONES = {
    "proposed": "warn",
    "reviewed": "warn",
    "ready": "good",
    "drafted": "good",
    "declined": "bad",
    "withdrawn": "bad",
}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+\-() ]{6,30}$")
_CONTACTISH_RE = re.compile(
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}|"
    r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d(?:[-\s]?\d{4}){2}(?!\d)|"
    r"(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)|"
    r"(?<!\d)\d{17}[\dXx](?!\d)|"
    r"(?<!\d)\d{16,19}(?!\d)"
)


def text(value: Any) -> str:
    return str(value or "").strip()


def one_line(value: Any, limit: int = 240) -> str:
    return " ".join(text(value).split())[:limit]


def normalize_tags(value: Any, label: str = "议题") -> list[str]:
    """只允许受控词汇，去重并保留稳定顺序。"""
    if isinstance(value, str):
        raw = re.split(r"[,，、;；\n]+", value)
    elif isinstance(value, Iterable):
        raw = [str(item) for item in value]
    else:
        raw = []
    out: list[str] = []
    for item in raw:
        tag = text(item)
        if not tag:
            continue
        if tag not in TOPIC_VOCAB:
            raise DomainError(f"{label}里有未登记的标签：{tag}")
        if tag not in out:
            out.append(tag)
    if not out:
        raise DomainError(f"{label}至少需要一个标签")
    return out


def validate_member(values: dict[str, Any]) -> dict[str, Any]:
    name = one_line(values.get("name"), 80)
    if not name:
        raise DomainError("成员姓名不能为空")
    role = one_line(values.get("role"), 80)
    organization = one_line(values.get("organization"), 100)
    email = one_line(values.get("email"), 160)
    phone = one_line(values.get("phone"), 40)
    if email and not EMAIL_RE.match(email):
        raise DomainError("邮箱格式不正确；可以留空")
    if phone and not PHONE_RE.match(phone):
        raise DomainError("电话格式不正确；可以留空")
    if not email and not phone:
        raise DomainError("至少留一种联系方式，且只在双方同意后展示")
    offers_text = one_line(values.get("offers_text"), 1200)
    needs_text = one_line(values.get("needs_text"), 1200)
    if not offers_text or not needs_text:
        raise DomainError("「能提供什么」和「想找什么」都要填写原话")
    offer_tags = normalize_tags(values.get("offer_tags"), "能提供的议题")
    need_tags = normalize_tags(values.get("need_tags"), "想找的议题")
    return {
        "name": name,
        "role": role,
        "organization": organization,
        "email": email,
        "phone": phone,
        "contact_note": one_line(values.get("contact_note"), 200),
        "offers_text": offers_text,
        "needs_text": needs_text,
        "offer_tags": offer_tags,
        "need_tags": need_tags,
        "source_note": one_line(values.get("source_note") or "成员自填", 200),
    }


def mask_email(value: str) -> str:
    raw = text(value)
    if not raw:
        return ""
    local, _, domain = raw.partition("@")
    keep = local[:1] if local else "*"
    return f"{keep}***@{domain}" if domain else f"{keep}***"


def mask_phone(value: str) -> str:
    raw = text(value)
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 7:
        return "***"
    return f"{digits[:3]}****{digits[-4:]}"


def masked_contact(member: dict[str, Any]) -> str:
    parts = [mask_email(member.get("email", "")), mask_phone(member.get("phone", ""))]
    return " · ".join(part for part in parts if part) or "未留联系方式"


def full_contact(member: dict[str, Any]) -> str:
    parts = [text(member.get("email")), text(member.get("phone"))]
    return " · ".join(part for part in parts if part) or "未留联系方式"


def quote_for_tag(raw: str, tag: str) -> str:
    """从原话里找包含标签的那一小句，引用而不是改写。"""
    value = text(raw)
    if not value:
        return ""
    for part in re.split(r"[。！？；，,\n]+", value):
        part = part.strip(" \t\r\n。！？；，,")
        if tag and tag in part:
            return part
    return value.rstrip("。！？；，, ")


def shared_rationale(a: dict[str, Any], ta: dict[str, Any],
                     b: dict[str, Any], tb: dict[str, Any]) -> list[dict[str, str]]:
    """只把 A 提供→B 需要、B 提供→A 需要这两个方向写成理由。"""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(topic: str, provider: dict[str, Any], provider_terms: dict[str, Any],
            seeker: dict[str, Any], seeker_terms: dict[str, Any]) -> None:
        key = (topic, provider["id"], seeker["id"])
        if key in seen:
            return
        seen.add(key)
        out.append({
            "topic": topic,
            "provider_id": provider["id"],
            "provider_name": provider["name"],
            "provider_quote": quote_for_tag(provider_terms.get("offers_text", ""), topic),
            "seeker_id": seeker["id"],
            "seeker_name": seeker["name"],
            "seeker_quote": quote_for_tag(seeker_terms.get("needs_text", ""), topic),
        })

    for topic in ta.get("offer_tags", []):
        if topic in tb.get("need_tags", []):
            add(str(topic), a, ta, b, tb)
    for topic in tb.get("offer_tags", []):
        if topic in ta.get("need_tags", []):
            add(str(topic), b, tb, a, ta)
    return out


def shared_topics(rationale: list[dict[str, str]]) -> list[str]:
    out: list[str] = []
    for item in rationale:
        topic = text(item.get("topic"))
        if topic and topic not in out:
            out.append(topic)
    return out


def consent_map(consents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {text(item.get("member_id")): item for item in consents if item.get("member_id")}


def both_consented(match: dict[str, Any], consents: list[dict[str, Any]]) -> bool:
    cmap = consent_map(consents)
    a = cmap.get(text(match.get("member_a_id")), {})
    b = cmap.get(text(match.get("member_b_id")), {})
    return a.get("status") == "yes" and b.get("status") == "yes"


def terms_active(terms_by_member: dict[str, dict[str, Any]], match: dict[str, Any]) -> bool:
    a = terms_by_member.get(text(match.get("member_a_id")), {})
    b = terms_by_member.get(text(match.get("member_b_id")), {})
    return a.get("status") == "active" and b.get("status") == "active"


def match_state(match: dict[str, Any], consents: list[dict[str, Any]],
                terms_by_member: dict[str, dict[str, Any]],
                draft: dict[str, Any] | None = None) -> str:
    statuses = {text(item.get("member_id")): item.get("status") for item in consents}
    if (match.get("status") == "withdrawn" or "withdrawn" in statuses.values()
            or not terms_active(terms_by_member, match)):
        return "withdrawn"
    if match.get("status") == "declined" or "no" in statuses.values():
        return "declined"
    if match.get("status") == "proposed":
        return "proposed"
    if both_consented(match, consents):
        return "drafted" if draft and draft.get("status") == "active" else "ready"
    return "reviewed"


def can_generate_draft(match: dict[str, Any], consents: list[dict[str, Any]],
                       terms_by_member: dict[str, dict[str, Any]]) -> bool:
    """双方明确同意、条款仍有效、配对已复核后，才允许生成含联系方式的草稿。"""
    if match.get("status") in ("proposed", "declined", "withdrawn", "closed"):
        return False
    if not terms_active(terms_by_member, match):
        return False
    return both_consented(match, consents)


def contacts_unlocked(match: dict[str, Any], consents: list[dict[str, Any]],
                      terms_by_member: dict[str, str | dict[str, Any]]) -> bool:
    return can_generate_draft(match, consents, terms_by_member)  # type: ignore[arg-type]


def state_label(state: str) -> str:
    return STATE_LABELS.get(state, state)


def state_tone(state: str) -> str:
    return STATE_TONES.get(state, "muted")


def action_label(state: str) -> str:
    return {
        "proposed": "复核这首配对",
        "reviewed": "记录双方意愿",
        "ready": "生成引荐稿",
        "drafted": "打开引荐稿",
        "declined": "查看记录",
        "withdrawn": "查看撤回原因",
    }.get(state, "打开")


def _clean_quote(value: Any) -> str:
    return one_line(value, 300)


def build_draft_body(match: dict[str, Any], a: dict[str, Any], b: dict[str, Any],
                     ta: dict[str, Any], tb: dict[str, Any],
                     consents: list[dict[str, Any]],
                     rationale: list[dict[str, str]] | None = None) -> str:
    """生成不含联系方式正文；联系方式由渲染/导出层按同意状态追加。"""
    reasons = rationale if rationale is not None else shared_rationale(a, ta, b, tb)
    if not reasons:
        raise DomainError("双方没有可核对的共同议题，不能生成引荐稿")
    topics = shared_topics(reasons)
    lines = [
        "你好，",
        "",
        f"想介绍 {a['name']} 和 {b['name']} 认识。",
        "",
        f"共同议题：{'、'.join(topics)}。",
        "",
        "可核对的依据：",
    ]
    for reason in reasons:
        lines.append(
            f"- {reason['topic']}：{reason['provider_name']} 提供「{_clean_quote(reason['provider_quote'])}」；"
            f"{reason['seeker_name']} 需要「{_clean_quote(reason['seeker_quote'])}」。"
        )
    lines += [
        "",
        f"建议开场：{a['name']} 这边是「{a.get('role') or '成员'}」"
        f"{'，' + a['organization'] if a.get('organization') else ''}；"
        f"{b['name']} 这边是「{b.get('role') or '成员'}」"
        f"{'，' + b['organization'] if b.get('organization') else ''}。"
        "如果双方方便，可以先约 20 分钟聊聊最近一个具体合作，再决定是否继续。",
        "",
        f"双方意愿：{a['name']} {CONSENT_LABELS.get(consent_map(consents).get(a['id'], {}).get('status', 'pending'), '待回应')}；"
        f"{b['name']} {CONSENT_LABELS.get(consent_map(consents).get(b['id'], {}).get('status', 'pending'), '待回应')}。",
    ]
    return "\n".join(lines).strip() + "\n"


def subject_for(a: dict[str, Any], b: dict[str, Any], topics: list[str]) -> str:
    topic_text = "、".join(topics[:2]) or "共同议题"
    return f"{a['name']} × {b['name']}：{topic_text}"


def contact_block(match: dict[str, Any], a: dict[str, Any], b: dict[str, Any],
                  consents: list[dict[str, Any]], terms_by_member: dict[str, dict[str, Any]]) -> str:
    """只有双方同意时才返回完整联系方式。"""
    if not can_generate_draft(match, consents, terms_by_member):
        return ""
    return (
        "联系方式（双方已授权）：\n"
        f"- {a['name']} · {full_contact(a)}\n"
        f"- {b['name']} · {full_contact(b)}\n"
    )


def redact_contacts(value: str) -> str:
    """模型或用户粘贴的内容不直接决定联系方式，统一遮掉后再落到草稿正文。"""
    return _CONTACTISH_RE.sub("[联系方式由系统按授权填入]", value)


def draft_markdown(subject: str, body: str, unlocked_contacts: str = "") -> str:
    content = body.strip()
    if unlocked_contacts:
        content += "\n\n" + unlocked_contacts.strip()
    return f"# {subject}\n\n{content}\n"


__all__ = [
    "TOPIC_VOCAB",
    "CONSENT_LABELS",
    "STATE_LABELS",
    "STATE_TONES",
    "DomainError",
    "action_label",
    "both_consented",
    "build_draft_body",
    "can_generate_draft",
    "contact_block",
    "consent_map",
    "contacts_unlocked",
    "draft_markdown",
    "full_contact",
    "mask_email",
    "mask_phone",
    "masked_contact",
    "match_state",
    "normalize_tags",
    "quote_for_tag",
    "redact_contacts",
    "shared_rationale",
    "shared_topics",
    "state_label",
    "state_tone",
    "subject_for",
    "terms_active",
    "validate_member",
]
