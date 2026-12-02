"""引荐同意：共同议题、双方状态、联系方式可见性。"""

from __future__ import annotations

from typing import Any

from ._base import DomainError, finish, list_section, rows, table_section


def run(fields: dict[str, Any]) -> dict[str, Any]:
    members = rows(str(fields.get("members", "")), ("id", "name", "offers", "needs", "contact"), "成员")
    consents = rows(str(fields.get("consents", "")), ("pair", "side", "status"), "同意")
    by_id = {m["id"]: m for m in members}
    consent = {(c["pair"], c["side"]): c["status"].lower() for c in consents}
    pairs = {c["pair"] for c in consents}
    out, drafts = [], []
    for pair in sorted(pairs):
        parts = pair.split("-")
        if len(parts) != 2 or not all(p in by_id for p in parts):
            raise DomainError(f"同意记录引用了未知配对：{pair}")
        a, b = by_id[parts[0]], by_id[parts[1]]
        shared = [
            x
            for x in [t.strip() for t in a["offers"].split(",")]
            if x and x in [y.strip() for y in b["needs"].split(",")]
        ]
        shared += [
            x
            for x in [t.strip() for t in b["offers"].split(",")]
            if x and x in [y.strip() for y in a["needs"].split(",")]
        ]
        s1, s2 = consent.get((pair, a["id"]), "未回应"), consent.get((pair, b["id"]), "未回应")
        if s1 == "yes" and s2 == "yes":
            drafts.append(
                f"{a['name']} ↔ {b['name']}：共同议题 {'、'.join(shared) or '需人工补'}；联系方式 {a['contact']} / {b['contact']}"
            )
            state = "可起草"
        else:
            state = "待同意"
        out.append([a["name"], b["name"], "、".join(shared) or "无", s1, s2, state])
    status = "partial" if not drafts else "ok"
    summary = f"{len(pairs)} 对候选，{len(drafts)} 对可起草。"
    sections = [
        table_section("配对状态", ["成员A", "成员B", "共同议题", "A 意愿", "B 意愿", "结论"], out),
        list_section("可复制草稿", drafts or ["双方未同意，不生成联系方式。"]),
    ]
    return finish(
        status,
        "引荐候选",
        summary,
        [
            {"label": "候选对", "value": str(len(pairs))},
            {"label": "可起草", "value": str(len(drafts))},
            {"label": "待同意", "value": str(len(pairs) - len(drafts))},
        ],
        sections,
        "引荐草稿.csv",
        ["a", "b", "topics", "a_status", "b_status", "result"],
        out,
    )
