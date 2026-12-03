"""应用用例与可复核导出。

Web 和 CLI 只通过这里读取工作台视图和生成产物；所有联系方式可见性都先经过
`domain.intro` 的双方同意检查，导出层不再自行猜测。
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from warm_intro.adapters import db
from warm_intro.domain._base import DomainError
from warm_intro.domain.intro import (
    CONSENT_LABELS,
    action_label,
    can_generate_draft,
    contact_block,
    draft_markdown,
    full_contact,
    masked_contact,
    match_state,
    state_label,
    state_tone,
)
from warm_intro.domain.reconcile import run

TZ = timezone(timedelta(hours=8))
SNAPSHOT_AT = "2026-11-30T18:00:00+08:00"


def execute(fields: dict[str, Any]) -> dict[str, Any]:
    """旧版 CSV 工作流；新版主流程走成员/配对/同意页面。"""
    result = run(fields)
    return {
        "id": uuid4().hex[:12],
        "kind": "warm-intro",
        "status": result.get("status", "ok"),
        "created_at": datetime.now(TZ).replace(microsecond=0).isoformat(),
        "fields": fields,
        "result": result,
        "summary": result.get("summary", ""),
    }


def _consent_status(card_consents: list[dict[str, Any]], member_id: str) -> str:
    for row in card_consents:
        if row.get("member_id") == member_id:
            return str(row.get("status") or "pending")
    return "pending"


def match_card(
    match: dict[str, Any],
    members: dict[str, dict[str, Any]],
    terms: dict[str, dict[str, Any]],
    consents: list[dict[str, Any]],
    draft: dict[str, Any] | None = None,
) -> dict[str, Any]:
    a = members.get(match["member_a_id"], {})
    b = members.get(match["member_b_id"], {})
    ta = terms.get(match["member_a_id"], {})
    tb = terms.get(match["member_b_id"], {})
    state = match_state(match, consents, terms, draft)
    unlocked = state in ("ready", "drafted") and can_generate_draft(match, consents, terms)
    return {
        **match,
        "a": a,
        "b": b,
        "ta": ta,
        "tb": tb,
        "consents": consents,
        "a_consent": _consent_status(consents, match["member_a_id"]),
        "b_consent": _consent_status(consents, match["member_b_id"]),
        "a_consent_label": CONSENT_LABELS.get(_consent_status(consents, match["member_a_id"]), "待回应"),
        "b_consent_label": CONSENT_LABELS.get(_consent_status(consents, match["member_b_id"]), "待回应"),
        "state": state,
        "state_label": state_label(state),
        "state_tone": state_tone(state),
        "action_label": action_label(state),
        "contacts_unlocked": unlocked,
        "a_contact": masked_contact(a),
        "b_contact": masked_contact(b),
        "a_contact_full": full_contact(a),
        "b_contact_full": full_contact(b),
        "draft": draft,
    }


def all_matches() -> list[dict[str, Any]]:
    members = {row["id"]: row for row in db.list_members()}
    terms = db.terms_by_member()
    consents_all = db.list_consents_all()
    drafts = db.list_drafts()
    out = []
    for match in db.list_matches():
        cs = [row for row in consents_all if row["match_id"] == match["id"]]
        draft = next((row for row in drafts if row["match_id"] == match["id"] and row["status"] == "active"), None)
        out.append(match_card(match, members, terms, cs, draft))
    priority = {"proposed": 0, "reviewed": 1, "ready": 2, "drafted": 3, "declined": 4, "withdrawn": 5}
    out.sort(key=lambda row: (priority.get(row["state"], 9), row.get("created_at", "")), reverse=False)
    return out


def get_match_card(match_id: str) -> dict[str, Any] | None:
    match = db.get_match(match_id)
    if match is None:
        return None
    members = {row["id"]: row for row in db.list_members()}
    terms = db.terms_by_member()
    consents = db.list_consents(match_id)
    draft = db.active_draft_for(match_id)
    return match_card(match, members, terms, consents, draft)


def member_cards() -> list[dict[str, Any]]:
    members = db.list_members()
    terms = db.terms_by_member()
    matches = all_matches()
    out = []
    for member in members:
        related = [row for row in matches if member["id"] in (row["member_a_id"], row["member_b_id"])]
        unlocked = any(row["contacts_unlocked"] for row in related)
        out.append(
            {
                **member,
                "terms": terms.get(member["id"], {}),
                "matches": related,
                "contact_display": masked_contact(member),
                "contact_unlocked": unlocked,
                "match_count": len(related),
            }
        )
    return out


def member_detail(member_id: str) -> dict[str, Any] | None:
    member = db.get_member(member_id)
    if member is None:
        return None
    terms = db.get_terms(member_id) or {}
    related = [row for row in all_matches() if member_id in (row["member_a_id"], row["member_b_id"])]
    unlocked = any(row["contacts_unlocked"] for row in related)
    requests = [row for row in db.list_requests() if row["member_id"] == member_id]
    return {
        **member,
        "terms": terms,
        "matches": related,
        "requests": requests,
        "contact_display": masked_contact(member),
        "contact_unlocked": unlocked,
    }


def draft_detail(draft_id: str) -> dict[str, Any] | None:
    draft = db.get_draft(draft_id)
    if draft is None:
        return None
    match = get_match_card(draft["match_id"])
    if match is None:
        return None
    unlocked = bool(match["contacts_unlocked"] and draft["status"] == "active")
    term_map = {match["a"]["id"]: match["ta"], match["b"]["id"]: match["tb"]}
    contacts = contact_block(match, match["a"], match["b"], match["consents"], term_map) if unlocked else ""
    return {
        **draft,
        "match": match,
        "contacts_unlocked": unlocked,
        "contacts": contacts,
        "full_text": draft_markdown(draft["subject"], draft["body"], contacts),
    }


def dashboard() -> dict[str, Any]:
    matches = all_matches()
    counts = db.summary_counts()
    return {
        "counts": counts,
        "pending": [row for row in matches if row["state"] in ("proposed", "reviewed")],
        "ready": [row for row in matches if row["state"] == "ready"],
        "drafted": [row for row in matches if row["state"] == "drafted"],
        "closed": [row for row in matches if row["state"] in ("declined", "withdrawn")],
        "matches": matches,
        "members": member_cards(),
        "activity": db.list_activity(12),
    }


def _csv_bytes(header: list[str], rows: list[list[Any]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def _state_counts(matches: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in matches:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    return counts


def build_exports() -> dict[str, Any]:
    matches = all_matches()
    members = db.list_members()
    terms = db.terms_by_member()
    drafts = db.list_drafts()
    counts = db.summary_counts()
    queue_rows = []
    for row in matches:
        queue_rows.append(
            [
                row["id"],
                row["a"].get("name", ""),
                row["b"].get("name", ""),
                "、".join(row.get("shared_topics", [])),
                row["a_consent"],
                row["b_consent"],
                row["state"],
                row["action_label"],
            ]
        )
    queue_csv = _csv_bytes(
        ["match_id", "member_a", "member_b", "shared_topics", "a_consent", "b_consent", "state", "next_action"],
        queue_rows,
    )
    member_rows = []
    for row in members:
        t = terms.get(row["id"], {})
        member_rows.append(
            [
                row["id"],
                row["name"],
                row["role"],
                row["organization"],
                "、".join(t.get("offer_tags", [])),
                "、".join(t.get("need_tags", [])),
                row["status"],
                row["contact_note"],
                masked_contact(row),
            ]
        )
    members_csv = _csv_bytes(
        ["member_id", "name", "role", "organization", "offers", "needs", "status", "contact_note", "contact_masked"],
        member_rows,
    )
    consent_rows = []
    for row in matches:
        for consent in row["consents"]:
            consent_rows.append(
                [row["id"], consent["member_id"], consent["status"], consent["note"], consent["updated_at"]]
            )
    consents_csv = _csv_bytes(["match_id", "member_id", "status", "note", "updated_at"], consent_rows)
    draft_rows = []
    draft_files: dict[str, bytes] = {}
    for draft in drafts:
        view = draft_detail(draft["id"])
        if view is None:
            continue
        unlocked = bool(view["contacts_unlocked"])
        draft_rows.append(
            [
                draft["id"],
                draft["match_id"],
                draft["revision"],
                draft["subject"],
                draft["status"],
                "yes" if unlocked else "no",
                draft["created_at"],
            ]
        )
        draft_files[f"drafts/{draft['id']}.md"] = view["full_text"].encode("utf-8")
    drafts_csv = _csv_bytes(
        ["draft_id", "match_id", "revision", "subject", "status", "contact_exposed", "created_at"],
        draft_rows,
    )
    check = {
        "product": "Warm Intro",
        "version": "0.1.12",
        "snapshot_at": SNAPSHOT_AT,
        "members": len(members),
        "matches": len(matches),
        "states": _state_counts(matches),
        "drafts": len(drafts),
        "active_drafts": counts["active_drafts"],
        "contact_unlocked_matches": counts["contact_unlocked"],
        "export_contact_policy": "只有双方同意且草稿有效的引荐稿包含联系方式；队列、成员和同意导出只含掩码。",
        "pending_review": [row["id"] for row in matches if row["state"] == "proposed"],
        "pending_consent": [row["id"] for row in matches if row["state"] == "reviewed"],
    }
    check_json = (json.dumps(check, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    readme = (
        "Warm Intro v0.1.12 导出包\n"
        "\n"
        "intro-queue.csv：配对、共同议题、双方意愿和当前状态；不含联系方式。\n"
        "members.csv：成员名册与意向标签；联系方式仅列掩码。\n"
        "consents.csv：每次意愿记录；不含联系方式。\n"
        "drafts/index.csv：草稿清单；contact_exposed 表示是否含完整联系方式。\n"
        "drafts/*.md：当前有效草稿。只有双方同意且未撤回的草稿才带联系方式。\n"
        "check.json：本次导出快照和隐私边界。\n"
        "\n"
        "样例数据为虚构人物，不代表真实用户。\n"
    ).encode("utf-8")
    files = {
        "intro-queue.csv": queue_csv,
        "members.csv": members_csv,
        "consents.csv": consents_csv,
        "drafts/index.csv": drafts_csv,
        "check.json": check_json,
        "README.txt": readme,
        **draft_files,
    }
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items()))
    files["SHA256SUMS.txt"] = sums.encode("utf-8")
    pack = _zip_bytes(files)
    return {
        "files": files,
        "pack": pack,
        "hashes": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        "check": check,
    }


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 30, 18, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, files[name])
    return out.getvalue()


def export_file(name: str) -> tuple[bytes, str] | None:
    exports = build_exports()
    if name == "pack":
        return exports["pack"], "warm-intro-pack.zip"
    data = exports["files"].get(name)
    if data is None:
        return None
    return data, name


__all__ = [
    "DomainError",
    "SNAPSHOT_AT",
    "all_matches",
    "build_exports",
    "dashboard",
    "draft_detail",
    "execute",
    "export_file",
    "get_match_card",
    "match_card",
    "member_cards",
    "member_detail",
]
