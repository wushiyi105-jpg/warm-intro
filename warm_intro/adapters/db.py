"""SQLite / SQLAlchemy 适配器。

业务表和旧版 `records` 表同时保留。新业务使用 `members`、`member_terms`、
`introduction_requests`、`matches`、`consents`、`consent_events`、`intro_drafts`、
`activity_log` 与 `assistant_drafts`；旧记录仍可打开。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import JSON, ForeignKey, Integer, String, Text, create_engine, func, inspect, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from warm_intro.domain._base import DomainError, NotFound, RevisionConflict, now_iso
from warm_intro.domain.intro import (
    build_draft_body,
    can_generate_draft,
    match_state,
    shared_rationale,
    shared_topics,
    subject_for,
    validate_member,
)

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("WARM_INTRO_DB", str(ROOT / "data" / "warm-intro.db")))


class Base(DeclarativeBase):
    pass


class Record(Base):
    """旧版单表记录，保留给 v0.1.1 的 CSV 工作流。"""

    __tablename__ = "records"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    kind: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(16), default="ok")
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class Member(Base):
    __tablename__ = "members"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), index=True)
    role: Mapped[str] = mapped_column(String(80), default="")
    organization: Mapped[str] = mapped_column(String(100), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    contact_note: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class MemberTerms(Base):
    __tablename__ = "member_terms"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(12), ForeignKey("members.id"), unique=True, index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    offers_text: Mapped[str] = mapped_column(Text)
    needs_text: Mapped[str] = mapped_column(Text)
    offer_tags: Mapped[list[str]] = mapped_column(JSON)
    need_tags: Mapped[list[str]] = mapped_column(JSON)
    source_note: Mapped[str] = mapped_column(String(200), default="成员自填")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    updated_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class IntroductionRequest(Base):
    __tablename__ = "introduction_requests"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(12), ForeignKey("members.id"), index=True)
    summary: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    request_id: Mapped[str | None] = mapped_column(String(12), nullable=True, index=True)
    member_a_id: Mapped[str] = mapped_column(String(12), ForeignKey("members.id"), index=True)
    member_b_id: Mapped[str] = mapped_column(String(12), ForeignKey("members.id"), index=True)
    shared_topics: Mapped[list[str]] = mapped_column(JSON)
    rationale: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="proposed", index=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), default=now_iso)
    reviewed_at: Mapped[str] = mapped_column(String(40), default="")


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    match_id: Mapped[str] = mapped_column(String(12), ForeignKey("matches.id"), index=True)
    member_id: Mapped[str] = mapped_column(String(12), ForeignKey("members.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    note: Mapped[str] = mapped_column(String(240), default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class ConsentEvent(Base):
    __tablename__ = "consent_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    match_id: Mapped[str] = mapped_column(String(12), ForeignKey("matches.id"), index=True)
    member_id: Mapped[str] = mapped_column(String(12), ForeignKey("members.id"), index=True)
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(240), default="")
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class IntroDraft(Base):
    __tablename__ = "intro_drafts"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    match_id: Mapped[str] = mapped_column(String(12), ForeignKey("matches.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    subject: Mapped[str] = mapped_column(String(180))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)
    updated_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class ActivityLog(Base):
    __tablename__ = "activity_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(24), index=True)
    entity_id: Mapped[str] = mapped_column(String(24), index=True)
    event: Mapped[str] = mapped_column(String(48))
    detail: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(80), default="本机管理员")
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)


class AssistantDraft(Base):
    __tablename__ = "assistant_drafts"
    id: Mapped[str] = mapped_column(String(12), primary_key=True)
    task: Mapped[str] = mapped_column(String(24), index=True)
    target_id: Mapped[str] = mapped_column(String(24), default="")
    text: Mapped[str] = mapped_column(Text)
    fields: Mapped[dict[str, Any]] = mapped_column(JSON)
    proposal: Mapped[dict[str, Any]] = mapped_column(JSON)
    model_label: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(16), default="draft")
    created_at: Mapped[str] = mapped_column(String(40), default=now_iso)
    applied_at: Mapped[str] = mapped_column(String(40), default="")


DB_PATH.parent.mkdir(parents=True, exist_ok=True)
engine = create_engine(f"sqlite:///{DB_PATH}", future=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def _migration_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{DB_PATH}")
    return cfg


def init_db(seed: bool = True) -> None:
    """空库升级到 head；只有旧 records 的库先 stamp 0001 再升级。"""
    tables = set(inspect(engine).get_table_names())
    if "members" not in tables:
        cfg = _migration_config()
        if "records" in tables:
            command.stamp(cfg, "0001")
        command.upgrade(cfg, "head")
    if seed:
        seed_database()


def seed_database(force: bool = False) -> None:
    with SessionLocal() as db:
        existing = db.scalar(select(func.count()).select_from(Member)) or 0
        if existing and not force:
            return
        if force:
            _clear_business(db)
        _seed_rows(db)
        db.commit()


def reset_database() -> None:
    """显式重建样例库；只用于 CLI 的 seed --reset，不在请求里自动调用。"""
    with SessionLocal() as db:
        _clear_business(db)
        db.query(Record).delete()
        db.commit()
    seed_database(force=True)


def _clear_business(db: Session) -> None:
    for model in (
        ConsentEvent,
        Consent,
        IntroDraft,
        Match,
        IntroductionRequest,
        MemberTerms,
        Member,
        ActivityLog,
        AssistantDraft,
    ):
        db.query(model).delete()
    db.flush()


def _seed_rows(db: Session) -> None:
    members = [
        (
            "M-001",
            "林岚",
            "品牌设计师",
            "岚野设计",
            "linlan@example.com",
            "13800001001",
            "工作日 10:00 后方便联系",
            "active",
            "2026-11-18T09:20:00+08:00",
        ),
        (
            "M-002",
            "周沐",
            "活动空间主理人",
            "桥下空间",
            "zhoumu@example.com",
            "13800001002",
            "先加微信，场地看档期",
            "active",
            "2026-11-18T10:05:00+08:00",
        ),
        (
            "M-003",
            "陈禾",
            "产品摄影师",
            "禾光影像",
            "chenhe@example.com",
            "13800001003",
            "拍摄档期通常提前一周约",
            "active",
            "2026-11-18T10:40:00+08:00",
        ),
        (
            "M-004",
            "许知",
            "品牌文案",
            "自由撰稿",
            "xuzhi@example.com",
            "13800001004",
            "白天写稿，晚上回消息",
            "active",
            "2026-11-18T11:15:00+08:00",
        ),
        (
            "M-005",
            "唐宁",
            "插画师",
            "宁画工作室",
            "tangning@example.com",
            "13800001005",
            "插画和视觉设计都可聊",
            "active",
            "2026-11-19T09:10:00+08:00",
        ),
        (
            "M-006",
            "顾言",
            "印刷顾问",
            "纸间印务",
            "guyan@example.com",
            "13800001006",
            "印刷打样可先寄小样",
            "active",
            "2026-11-19T09:45:00+08:00",
        ),
        (
            "M-007",
            "苏禾",
            "社群运营",
            "城南共创社",
            "suhe@example.com",
            "13800001007",
            "周三下午在共创社",
            "active",
            "2026-11-19T10:30:00+08:00",
        ),
        (
            "M-008",
            "方至",
            "本地化翻译",
            "言语之间",
            "fangzhi@example.com",
            "13800001008",
            "中英互译，可远程",
            "active",
            "2026-11-19T11:00:00+08:00",
        ),
    ]
    for row in members:
        member_id, name, role, org, email, phone, note, status, created = row
        db.add(
            Member(
                id=member_id,
                name=name,
                role=role,
                organization=org,
                email=email,
                phone=phone,
                contact_note=note,
                status=status,
                created_at=created,
                updated_at=created,
            )
        )

    terms_rows: list[tuple[str, str, str, str, list[str], list[str], str, str, str]] = [
        (
            "T-001",
            "M-001",
            "我可以做品牌设计，也接包装视觉。",
            "想找活动场地，也需要产品摄影。",
            ["品牌设计", "包装视觉"],
            ["活动场地", "产品摄影"],
            "成员自填 · 2026-11-18",
            "active",
            "2026-11-18T09:20:00+08:00",
        ),
        (
            "T-002",
            "M-002",
            "桥下空间可承接活动场地，也提供场地布置。",
            "正在找品牌设计，最好懂活动策划。",
            ["活动场地", "场地布置"],
            ["品牌设计", "活动策划"],
            "成员自填 · 2026-11-18",
            "active",
            "2026-11-18T10:05:00+08:00",
        ),
        (
            "T-003",
            "M-003",
            "我拍产品摄影，也接活动跟拍。",
            "想找品牌文案，活动场地也可以。",
            ["产品摄影", "活动跟拍"],
            ["品牌文案", "活动场地"],
            "成员自填 · 2026-11-18",
            "active",
            "2026-11-18T10:40:00+08:00",
        ),
        (
            "T-004",
            "M-004",
            "我写品牌文案和品牌故事。",
            "在找产品摄影，最好能活动跟拍。",
            ["品牌文案", "品牌故事"],
            ["产品摄影", "活动跟拍"],
            "成员自填 · 2026-11-18",
            "active",
            "2026-11-18T11:15:00+08:00",
        ),
        (
            "T-005",
            "M-005",
            "我画插画，也做视觉设计。",
            "想找印刷和展陈合作。",
            ["插画", "视觉设计"],
            ["印刷", "展陈"],
            "成员自填 · 2026-11-19",
            "active",
            "2026-11-19T09:10:00+08:00",
        ),
        (
            "T-006",
            "M-006",
            "我们做印刷，也接展陈。",
            "在找插画，包装视觉也可以。",
            ["印刷", "展陈"],
            ["插画", "包装视觉"],
            "成员自填 · 2026-11-19",
            "active",
            "2026-11-19T09:45:00+08:00",
        ),
        (
            "T-007",
            "M-007",
            "我负责社群运营，也能做活动策划。",
            "想找活动跟拍和场地布置。",
            ["社群运营", "活动策划"],
            ["活动跟拍", "场地布置"],
            "成员自填 · 2026-11-19",
            "active",
            "2026-11-19T10:30:00+08:00",
        ),
        (
            "T-008",
            "M-008",
            "我做翻译和本地化。",
            "想找品牌设计，也想认识社群运营。",
            ["翻译", "本地化"],
            ["品牌设计", "社群运营"],
            "成员自填 · 2026-11-19",
            "active",
            "2026-11-19T11:00:00+08:00",
        ),
    ]
    for term_row in terms_rows:
        tid, mid, offers, needs, otags, ntags, source, status, updated = term_row
        db.add(
            MemberTerms(
                id=tid,
                member_id=mid,
                revision=1,
                offers_text=offers,
                needs_text=needs,
                offer_tags=otags,
                need_tags=ntags,
                source_note=source,
                status=status,
                updated_at=updated,
            )
        )

    requests = [
        ("R-001", "M-001", "想找能承接秋冬发布会的场地，最好能一起做现场布置。", "open", "2026-11-28T17:40:00+08:00"),
        ("R-002", "M-004", "想找产品拍摄与活动跟拍，品牌文案可以互换。", "open", "2026-11-28T18:05:00+08:00"),
        ("R-003", "M-005", "想找印刷和展陈合作，插画与视觉设计可以互换。", "open", "2026-11-29T09:20:00+08:00"),
        ("R-004", "M-007", "想找社群运营和活动策划搭档，活动跟拍也可以聊。", "open", "2026-11-29T09:50:00+08:00"),
    ]
    for rid, mid, summary, status, created in requests:
        db.add(IntroductionRequest(id=rid, member_id=mid, summary=summary, status=status, created_at=created))

    member_map = {
        row[0]: {
            "id": row[0],
            "name": row[1],
            "role": row[2],
            "organization": row[3],
            "email": row[4],
            "phone": row[5],
            "contact_note": row[6],
            "status": row[7],
        }
        for row in members
    }
    terms_map = {
        row[1]: {
            "member_id": row[1],
            "offers_text": row[2],
            "needs_text": row[3],
            "offer_tags": row[4],
            "need_tags": row[5],
            "status": row[7],
            "revision": 1,
        }
        for row in terms_rows
    }

    def add_match(
        mid: str, request_id: str | None, a_id: str, b_id: str, status: str, note: str, created: str, reviewed: str = ""
    ) -> None:
        a, b = member_map[a_id], member_map[b_id]
        ta, tb = terms_map[a_id], terms_map[b_id]
        reasons = shared_rationale(a, ta, b, tb)
        if not reasons:
            raise RuntimeError(f"seed match {mid} has no shared topic")
        db.add(
            Match(
                id=mid,
                request_id=request_id,
                member_a_id=a_id,
                member_b_id=b_id,
                shared_topics=shared_topics(reasons),
                rationale=reasons,
                status=status,
                review_note=note,
                revision=1,
                created_at=created,
                updated_at=reviewed or created,
                reviewed_at=reviewed,
            )
        )

    add_match(
        "W-001",
        "R-001",
        "M-001",
        "M-002",
        "reviewed",
        "M2 下半年档期已满，先不引荐；保留这次核对。",
        "2026-11-28T17:45:00+08:00",
        "2026-11-29T15:10:00+08:00",
    )
    add_match(
        "W-002",
        "R-002",
        "M-003",
        "M-004",
        "reviewed",
        "双方需求互补，进入意愿征询。",
        "2026-11-28T18:10:00+08:00",
        "2026-11-29T10:05:00+08:00",
    )
    add_match(
        "W-003",
        "R-003",
        "M-005",
        "M-006",
        "reviewed",
        "插画与印刷、展陈三项互补，先问双方意愿。",
        "2026-11-29T09:25:00+08:00",
        "2026-11-29T15:50:00+08:00",
    )
    add_match(
        "W-004",
        "R-004",
        "M-007",
        "M-008",
        "withdrawn",
        "M8 在生成草稿前撤回，联系方式保持不可见。",
        "2026-11-29T09:55:00+08:00",
        "2026-11-29T16:20:00+08:00",
    )
    add_match("W-005", None, "M-002", "M-003", "proposed", "", "2026-11-29T17:00:00+08:00")

    consent_rows = [
        ("C-001", "W-001", "M-001", "yes", "愿意先聊 20 分钟", "2026-11-29T15:12:00+08:00"),
        ("C-002", "W-001", "M-002", "no", "档期到年底已满", "2026-11-29T15:20:00+08:00"),
        ("C-003", "W-002", "M-003", "yes", "可以约下周", "2026-11-29T10:15:00+08:00"),
        ("C-004", "W-002", "M-004", "yes", "同意先交换联系方式", "2026-11-29T10:20:00+08:00"),
        ("C-005", "W-003", "M-005", "yes", "愿意了解印刷合作", "2026-11-29T16:00:00+08:00"),
        ("C-006", "W-003", "M-006", "pending", "还没回复", "2026-11-29T16:00:00+08:00"),
        ("C-007", "W-004", "M-007", "yes", "愿意先聊", "2026-11-29T16:10:00+08:00"),
        ("C-008", "W-004", "M-008", "withdrawn", "个人原因撤回，不再引荐", "2026-11-29T16:25:00+08:00"),
        ("C-009", "W-005", "M-002", "pending", "", "2026-11-29T17:00:00+08:00"),
        ("C-010", "W-005", "M-003", "pending", "", "2026-11-29T17:00:00+08:00"),
    ]
    for cid, wid, mid, status, note, updated in consent_rows:
        db.add(Consent(id=cid, match_id=wid, member_id=mid, status=status, note=note, revision=1, updated_at=updated))
        db.add(ConsentEvent(match_id=wid, member_id=mid, status=status, note=note, created_at=updated))

    w2 = {
        "id": "W-002",
        "status": "reviewed",
        "member_a_id": "M-003",
        "member_b_id": "M-004",
    }
    w2_consents = [
        {"member_id": "M-003", "status": "yes"},
        {"member_id": "M-004", "status": "yes"},
    ]
    body = build_draft_body(
        w2, member_map["M-003"], member_map["M-004"], terms_map["M-003"], terms_map["M-004"], w2_consents
    )
    db.add(
        IntroDraft(
            id="D-001",
            match_id="W-002",
            revision=1,
            subject=subject_for(
                member_map["M-003"],
                member_map["M-004"],
                shared_topics(
                    shared_rationale(member_map["M-003"], terms_map["M-003"], member_map["M-004"], terms_map["M-004"])
                ),
            ),
            body=body,
            status="active",
            created_at="2026-11-29T10:30:00+08:00",
            updated_at="2026-11-29T10:30:00+08:00",
        )
    )

    events = [
        ("match", "W-001", "reviewed", "M1/M2 配对被复核；M2 表示档期已满", "本机管理员", "2026-11-29T15:10:00+08:00"),
        ("match", "W-001", "declined", "M2 拒绝，联系方式保持不可见", "本机管理员", "2026-11-29T15:20:00+08:00"),
        ("match", "W-002", "reviewed", "M3/M4 配对被复核，进入意愿征询", "本机管理员", "2026-11-29T10:05:00+08:00"),
        ("consent", "W-002", "yes", "M3、M4 均同意，可生成草稿", "本机管理员", "2026-11-29T10:20:00+08:00"),
        (
            "draft",
            "D-001",
            "created",
            "生成 W-002 引荐稿，联系方式按双方授权显示",
            "本机管理员",
            "2026-11-29T10:30:00+08:00",
        ),
        (
            "match",
            "W-003",
            "candidate",
            "M5/M6 存在插画、印刷、展陈三项互补",
            "本机管理员",
            "2026-11-29T09:25:00+08:00",
        ),
        ("match", "W-004", "withdrawn", "M8 在草稿生成前撤回，配对关闭", "本机管理员", "2026-11-29T16:25:00+08:00"),
        (
            "match",
            "W-005",
            "candidate",
            "M2/M3 存在活动场地一项互补，待复核",
            "本机管理员",
            "2026-11-29T17:00:00+08:00",
        ),
    ]
    for entity_type, entity_id, event, detail, actor, created in events:
        db.add(
            ActivityLog(
                entity_type=entity_type,
                entity_id=entity_id,
                event=event,
                detail=detail,
                actor=actor,
                created_at=created,
            )
        )


# ---------------------------------------------------------------------------
# 行转换


def _member_dict(row: Member) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "role": row.role,
        "organization": row.organization,
        "email": row.email,
        "phone": row.phone,
        "contact_note": row.contact_note,
        "status": row.status,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _terms_dict(row: MemberTerms) -> dict[str, Any]:
    return {
        "id": row.id,
        "member_id": row.member_id,
        "revision": row.revision,
        "offers_text": row.offers_text,
        "needs_text": row.needs_text,
        "offer_tags": list(row.offer_tags or []),
        "need_tags": list(row.need_tags or []),
        "source_note": row.source_note,
        "status": row.status,
        "updated_at": row.updated_at,
    }


def _request_dict(row: IntroductionRequest) -> dict[str, Any]:
    return {
        "id": row.id,
        "member_id": row.member_id,
        "summary": row.summary,
        "status": row.status,
        "created_at": row.created_at,
    }


def _match_dict(row: Match) -> dict[str, Any]:
    return {
        "id": row.id,
        "request_id": row.request_id,
        "member_a_id": row.member_a_id,
        "member_b_id": row.member_b_id,
        "shared_topics": list(row.shared_topics or []),
        "rationale": list(row.rationale or []),
        "status": row.status,
        "review_note": row.review_note,
        "revision": row.revision,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "reviewed_at": row.reviewed_at,
    }


def _consent_dict(row: Consent) -> dict[str, Any]:
    return {
        "id": row.id,
        "match_id": row.match_id,
        "member_id": row.member_id,
        "status": row.status,
        "note": row.note,
        "revision": row.revision,
        "updated_at": row.updated_at,
    }


def _draft_dict(row: IntroDraft) -> dict[str, Any]:
    return {
        "id": row.id,
        "match_id": row.match_id,
        "revision": row.revision,
        "subject": row.subject,
        "body": row.body,
        "status": row.status,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _assistant_dict(row: AssistantDraft) -> dict[str, Any]:
    return {
        "id": row.id,
        "task": row.task,
        "target_id": row.target_id,
        "text": row.text,
        "fields": row.fields,
        "proposal": row.proposal,
        "model_label": row.model_label,
        "status": row.status,
        "created_at": row.created_at,
        "applied_at": row.applied_at,
    }


# ---------------------------------------------------------------------------
# 查询与读取


def list_members(limit: int = 100) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(Member).order_by(Member.created_at.asc()).limit(limit)).all()
        return [_member_dict(row) for row in rows]


def get_member(member_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.get(Member, member_id)
        return _member_dict(row) if row else None


def list_terms() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(MemberTerms).order_by(MemberTerms.member_id.asc())).all()
        return [_terms_dict(row) for row in rows]


def terms_by_member() -> dict[str, dict[str, Any]]:
    return {row["member_id"]: row for row in list_terms()}


def get_terms(member_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.scalar(select(MemberTerms).where(MemberTerms.member_id == member_id))
        return _terms_dict(row) if row else None


def list_requests(limit: int = 100) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(IntroductionRequest).order_by(IntroductionRequest.created_at.desc()).limit(limit)
        ).all()
        return [_request_dict(row) for row in rows]


def get_request(request_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.get(IntroductionRequest, request_id)
        return _request_dict(row) if row else None


def list_matches(limit: int = 100) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(Match).order_by(Match.created_at.desc()).limit(limit)).all()
        return [_match_dict(row) for row in rows]


def get_match(match_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.get(Match, match_id)
        return _match_dict(row) if row else None


def list_consents(match_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(Consent).where(Consent.match_id == match_id).order_by(Consent.id)).all()
        return [_consent_dict(row) for row in rows]


def list_consents_all() -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(Consent).order_by(Consent.id)).all()
        return [_consent_dict(row) for row in rows]


def list_consent_events(match_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(
            select(ConsentEvent).where(ConsentEvent.match_id == match_id).order_by(ConsentEvent.id.desc())
        ).all()
        return [
            {
                "id": row.id,
                "match_id": row.match_id,
                "member_id": row.member_id,
                "status": row.status,
                "note": row.note,
                "created_at": row.created_at,
            }
            for row in rows
        ]


def list_drafts(match_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        stmt = select(IntroDraft).order_by(IntroDraft.created_at.desc()).limit(limit)
        if match_id:
            stmt = stmt.where(IntroDraft.match_id == match_id)
        return [_draft_dict(row) for row in db.scalars(stmt).all()]


def get_draft(draft_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.get(IntroDraft, draft_id)
        return _draft_dict(row) if row else None


def active_draft_for(match_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.scalar(
            select(IntroDraft)
            .where(IntroDraft.match_id == match_id, IntroDraft.status == "active")
            .order_by(IntroDraft.revision.desc())
        )
        return _draft_dict(row) if row else None


def get_assistant_draft(draft_id: str) -> dict[str, Any] | None:
    with SessionLocal() as db:
        row = db.get(AssistantDraft, draft_id)
        return _assistant_dict(row) if row else None


def list_activity(limit: int = 30) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.scalars(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(limit)).all()
        return [
            {
                "id": row.id,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "event": row.event,
                "detail": row.detail,
                "actor": row.actor,
                "created_at": row.created_at,
            }
            for row in rows
        ]


def _log(db: Session, entity_type: str, entity_id: str, event: str, detail: str, actor: str = "本机管理员") -> None:
    db.add(
        ActivityLog(
            entity_type=entity_type, entity_id=entity_id, event=event, detail=detail, actor=actor, created_at=now_iso()
        )
    )


# ---------------------------------------------------------------------------
# 写操作


def _next_id(db: Session, model: type[Any], prefix: str, width: int = 3) -> str:
    raw_ids: list[Any] = list(db.scalars(select(model.id)).all())
    rows: list[str] = [str(value) for value in raw_ids]
    nums = []
    for value in rows:
        if isinstance(value, str) and value.startswith(prefix):
            try:
                nums.append(int(value[len(prefix) :]))
            except ValueError:
                continue
    return f"{prefix}{max(nums, default=0) + 1:0{width}d}"


def create_member(values: dict[str, Any]) -> str:
    clean = validate_member(values)
    with SessionLocal.begin() as db:
        member_id = _next_id(db, Member, "M-")
        now = now_iso()
        db.add(
            Member(
                id=member_id,
                name=clean["name"],
                role=clean["role"],
                organization=clean["organization"],
                email=clean["email"],
                phone=clean["phone"],
                contact_note=clean["contact_note"],
                status="active",
                created_at=now,
                updated_at=now,
            )
        )
        db.add(
            MemberTerms(
                id=_next_id(db, MemberTerms, "T-"),
                member_id=member_id,
                revision=1,
                offers_text=clean["offers_text"],
                needs_text=clean["needs_text"],
                offer_tags=clean["offer_tags"],
                need_tags=clean["need_tags"],
                source_note=clean["source_note"],
                status="active",
                updated_at=now,
            )
        )
        _log(db, "member", member_id, "created", f"登记成员 {clean['name']}，联系方式默认隐藏")
    return member_id


def update_member(member_id: str, values: dict[str, Any], base_revision: int) -> None:
    clean = validate_member(values)
    with SessionLocal.begin() as db:
        member = db.get(Member, member_id)
        terms = db.scalar(select(MemberTerms).where(MemberTerms.member_id == member_id))
        if member is None or terms is None:
            raise NotFound("成员不存在")
        if terms.revision != base_revision:
            raise RevisionConflict(f"当前版本为 {terms.revision}，请刷新后再保存")
        member.name = clean["name"]
        member.role = clean["role"]
        member.organization = clean["organization"]
        member.email = clean["email"]
        member.phone = clean["phone"]
        member.contact_note = clean["contact_note"]
        member.updated_at = now_iso()
        terms.revision += 1
        terms.offers_text = clean["offers_text"]
        terms.needs_text = clean["needs_text"]
        terms.offer_tags = clean["offer_tags"]
        terms.need_tags = clean["need_tags"]
        terms.source_note = clean["source_note"]
        terms.updated_at = member.updated_at
        _log(db, "member", member_id, "updated", f"更新成员资料与意向，条款 r{terms.revision}")


def withdraw_member(member_id: str, note: str = "", base_revision: int = 0) -> None:
    with SessionLocal.begin() as db:
        member = db.get(Member, member_id)
        terms = db.scalar(select(MemberTerms).where(MemberTerms.member_id == member_id))
        if member is None or terms is None:
            raise NotFound("成员不存在")
        if base_revision and terms.revision != base_revision:
            raise RevisionConflict(f"当前版本为 {terms.revision}，请刷新后再撤回")
        if terms.status == "withdrawn":
            raise DomainError("该成员已经撤回意向")
        now = now_iso()
        member.status = "withdrawn"
        member.updated_at = now
        terms.status = "withdrawn"
        terms.revision += 1
        terms.updated_at = now
        matches = db.scalars(
            select(Match).where((Match.member_a_id == member_id) | (Match.member_b_id == member_id))
        ).all()
        for match in matches:
            if match.status in ("declined", "withdrawn", "closed"):
                continue
            match.status = "withdrawn"
            match.review_note = (note or "成员撤回意向").strip()[:500]
            match.revision += 1
            match.updated_at = now
            consents = db.scalars(select(Consent).where(Consent.match_id == match.id)).all()
            for consent in consents:
                if consent.member_id == member_id:
                    consent.status = "withdrawn"
                    consent.note = (note or "成员撤回意向").strip()[:240]
                    consent.revision += 1
                    consent.updated_at = now
                    db.add(
                        ConsentEvent(
                            match_id=match.id,
                            member_id=member_id,
                            status="withdrawn",
                            note=consent.note,
                            created_at=now,
                        )
                    )
            drafts = db.scalars(
                select(IntroDraft).where(IntroDraft.match_id == match.id, IntroDraft.status == "active")
            ).all()
            for draft in drafts:
                draft.status = "revoked"
                draft.updated_at = now
            _log(db, "match", match.id, "withdrawn", f"{member.name} 撤回意向；草稿和联系方式同步关闭")
        _log(db, "member", member_id, "withdrawn", note or "成员撤回意向，联系方式保持不可见")


def _existing_match(db: Session, a_id: str, b_id: str) -> Match | None:
    return db.scalar(
        select(Match).where(
            ((Match.member_a_id == a_id) & (Match.member_b_id == b_id))
            | ((Match.member_a_id == b_id) & (Match.member_b_id == a_id))
        )
    )


def _rationale_for(db: Session, a_id: str, b_id: str) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, str]]]:
    a = db.get(Member, a_id)
    b = db.get(Member, b_id)
    ta = db.scalar(select(MemberTerms).where(MemberTerms.member_id == a_id))
    tb = db.scalar(select(MemberTerms).where(MemberTerms.member_id == b_id))
    if a is None or b is None or ta is None or tb is None:
        raise NotFound("成员或意向不存在")
    if a.status != "active" or b.status != "active" or ta.status != "active" or tb.status != "active":
        raise DomainError("双方意向必须都在有效状态")
    return (
        _member_dict(a),
        _member_dict(b),
        shared_rationale(_member_dict(a), _terms_dict(ta), _member_dict(b), _terms_dict(tb)),
    )


def create_match(a_id: str, b_id: str, request_id: str | None = None) -> str:
    if a_id == b_id:
        raise DomainError("不能把成员和自己配对")
    with SessionLocal.begin() as db:
        if _existing_match(db, a_id, b_id):
            raise DomainError("这两位成员已经有候选记录")
        a, b, reasons = _rationale_for(db, a_id, b_id)
        if not reasons:
            raise DomainError("双方没有可核对的共同议题")
        match_id = _next_id(db, Match, "W-")
        now = now_iso()
        db.add(
            Match(
                id=match_id,
                request_id=request_id or None,
                member_a_id=a_id,
                member_b_id=b_id,
                shared_topics=shared_topics(reasons),
                rationale=reasons,
                status="proposed",
                review_note="",
                revision=1,
                created_at=now,
                updated_at=now,
                reviewed_at="",
            )
        )
        _log(
            db, "match", match_id, "candidate", f"{a['name']}/{b['name']} 生成候选：{'、'.join(shared_topics(reasons))}"
        )
    return match_id


def scan_candidates() -> int:
    """从当前有效意向里补生成候选；已有配对不重复创建。"""
    created = 0
    with SessionLocal() as db:
        members = db.scalars(select(Member).where(Member.status == "active")).all()
        pairs = [(a.id, b.id) for i, a in enumerate(members) for b in members[i + 1 :]]
        for a_id, b_id in pairs:
            if _existing_match(db, a_id, b_id):
                continue
            try:
                _, _, reasons = _rationale_for(db, a_id, b_id)
            except DomainError:
                continue
            if not reasons:
                continue
            match_id = _next_id(db, Match, "W-")
            now = now_iso()
            db.add(
                Match(
                    id=match_id,
                    request_id=None,
                    member_a_id=a_id,
                    member_b_id=b_id,
                    shared_topics=shared_topics(reasons),
                    rationale=reasons,
                    status="proposed",
                    review_note="",
                    revision=1,
                    created_at=now,
                    updated_at=now,
                    reviewed_at="",
                )
            )
            _log(db, "match", match_id, "candidate", "扫描意向时生成候选")
            created += 1
        db.commit()
    return created


def review_match(match_id: str, note: str, base_revision: int) -> None:
    with SessionLocal.begin() as db:
        match = db.get(Match, match_id)
        if match is None:
            raise NotFound("配对不存在")
        if match.revision != base_revision:
            raise RevisionConflict(f"当前版本为 {match.revision}，请刷新后再复核")
        if match.status in ("declined", "withdrawn", "closed"):
            raise DomainError("已关闭的配对不能重新复核")
        if not match.rationale:
            raise DomainError("配对没有可核对的共同议题")
        match.status = "reviewed"
        match.review_note = note.strip()[:500]
        match.reviewed_at = now_iso()
        match.updated_at = match.reviewed_at
        match.revision += 1
        _log(db, "match", match.id, "reviewed", note or "候选复核通过，进入双方意愿征询")


def decline_match(match_id: str, note: str, base_revision: int) -> None:
    with SessionLocal.begin() as db:
        match = db.get(Match, match_id)
        if match is None:
            raise NotFound("配对不存在")
        if match.revision != base_revision:
            raise RevisionConflict(f"当前版本为 {match.revision}，请刷新后再操作")
        match.status = "declined"
        match.review_note = note.strip()[:500] or "管理员判定暂不引荐"
        match.updated_at = now_iso()
        match.revision += 1
        _log(db, "match", match.id, "declined", match.review_note)


def record_consent(match_id: str, member_id: str, status: str, note: str, base_revision: int) -> None:
    if status not in ("pending", "yes", "no", "withdrawn"):
        raise DomainError("意愿状态只能是 pending、yes、no 或 withdrawn")
    with SessionLocal.begin() as db:
        match = db.get(Match, match_id)
        if match is None:
            raise NotFound("配对不存在")
        if match.revision != base_revision:
            raise RevisionConflict(f"当前版本为 {match.revision}，请刷新后再记录")
        if member_id not in (match.member_a_id, match.member_b_id):
            raise DomainError("该成员不属于这次配对")
        if match.status in ("declined", "withdrawn", "closed"):
            raise DomainError("这次配对已经关闭，不能再改意愿")
        consent = db.scalar(select(Consent).where(Consent.match_id == match_id, Consent.member_id == member_id))
        if consent is None:
            consent = Consent(
                id=f"C-{uuid4().hex[:8].upper()}",
                match_id=match_id,
                member_id=member_id,
                status="pending",
                note="",
                revision=1,
                updated_at=now_iso(),
            )
            db.add(consent)
        if consent.status == "withdrawn" and status != "withdrawn":
            raise DomainError("该成员已撤回，不能由后台改回；请让成员重新提交意向")
        consent.status = status
        consent.note = note.strip()[:240]
        consent.revision += 1
        consent.updated_at = now_iso()
        db.add(
            ConsentEvent(
                match_id=match_id, member_id=member_id, status=status, note=consent.note, created_at=consent.updated_at
            )
        )
        consents = db.scalars(select(Consent).where(Consent.match_id == match_id)).all()
        statuses = {row.member_id: row.status for row in consents}
        if "withdrawn" in statuses.values():
            match.status = "withdrawn"
            for draft in db.scalars(
                select(IntroDraft).where(IntroDraft.match_id == match_id, IntroDraft.status == "active")
            ).all():
                draft.status = "revoked"
                draft.updated_at = consent.updated_at
        elif "no" in statuses.values():
            match.status = "declined"
        elif statuses.get(match.member_a_id) == "yes" and statuses.get(match.member_b_id) == "yes":
            match.status = "ready"
        elif match.status not in ("proposed", "ready"):
            match.status = "reviewed"
        match.updated_at = consent.updated_at
        match.revision += 1
        _log(db, "consent", match_id, status, f"{member_id} 记录为 {status}；配对被重新计算")


def create_draft(match_id: str, body_override: str = "", subject_override: str = "", model_label: str = "") -> str:
    with SessionLocal.begin() as db:
        match_row = db.get(Match, match_id)
        if match_row is None:
            raise NotFound("配对不存在")
        match = _match_dict(match_row)
        consents = [_consent_dict(row) for row in db.scalars(select(Consent).where(Consent.match_id == match_id)).all()]
        terms = {row.member_id: _terms_dict(row) for row in db.scalars(select(MemberTerms)).all()}
        if not can_generate_draft(match, consents, terms):
            raise DomainError("双方尚未同时同意，不能生成含联系方式的引荐稿")
        a = db.get(Member, match["member_a_id"])
        b = db.get(Member, match["member_b_id"])
        ta = db.get(MemberTerms, terms[match["member_a_id"]]["id"])
        tb = db.get(MemberTerms, terms[match["member_b_id"]]["id"])
        if a is None or b is None or ta is None or tb is None:
            raise NotFound("成员资料不完整，不能生成草稿")
        reasons = list(match_row.rationale or [])
        body = (
            body_override.strip()[:7000]
            if body_override.strip()
            else build_draft_body(
                match, _member_dict(a), _member_dict(b), _terms_dict(ta), _terms_dict(tb), consents, reasons
            )
        )
        body = body.strip() + "\n"
        subject = (
            subject_override.strip()[:180]
            if subject_override.strip()
            else subject_for(_member_dict(a), _member_dict(b), list(match_row.shared_topics or []))
        )
        for old in db.scalars(
            select(IntroDraft).where(IntroDraft.match_id == match_id, IntroDraft.status == "active")
        ).all():
            old.status = "superseded"
            old.updated_at = now_iso()
        existing = db.scalars(select(IntroDraft).where(IntroDraft.match_id == match_id)).all()
        revision = max((row.revision for row in existing), default=0) + 1
        draft_id = _next_id(db, IntroDraft, "D-")
        now = now_iso()
        db.add(
            IntroDraft(
                id=draft_id,
                match_id=match_id,
                revision=revision,
                subject=subject,
                body=body,
                status="active",
                created_at=now,
                updated_at=now,
            )
        )
        if match_row.status not in ("ready", "drafted"):
            match_row.status = "ready"
            match_row.revision += 1
            match_row.updated_at = now
        _log(db, "draft", draft_id, "created", f"为 {match_id} 生成引荐稿 r{revision}；联系方式仅按双方授权显示")
        if model_label:
            _log(db, "draft", draft_id, "model_draft", f"措辞来源：{model_label}")
    return draft_id


def revoke_draft(draft_id: str, reason: str = "") -> None:
    with SessionLocal.begin() as db:
        draft = db.get(IntroDraft, draft_id)
        if draft is None:
            raise NotFound("草稿不存在")
        if draft.status != "active":
            raise DomainError("只有当前有效草稿可以撤回")
        draft.status = "revoked"
        draft.updated_at = now_iso()
        _log(db, "draft", draft_id, "revoked", reason or "手动撤回草稿；联系方式立即关闭")


def save_assistant_draft(
    task: str, target_id: str, text: str, fields: dict[str, Any], proposal: dict[str, Any], model_label: str
) -> str:
    draft_id = f"A-{uuid4().hex[:8].upper()}"
    with SessionLocal.begin() as db:
        db.add(
            AssistantDraft(
                id=draft_id,
                task=task,
                target_id=target_id,
                text=text,
                fields=fields,
                proposal=proposal,
                model_label=model_label,
                status="draft",
                created_at=now_iso(),
            )
        )
    return draft_id


def mark_assistant_applied(draft_id: str) -> None:
    with SessionLocal.begin() as db:
        row = db.get(AssistantDraft, draft_id)
        if row is None:
            raise NotFound("助手草稿不存在")
        row.status = "applied"
        row.applied_at = now_iso()


def summary_counts() -> dict[str, int]:
    with SessionLocal() as db:
        members = db.scalar(select(func.count()).select_from(Member)) or 0
        active_members = db.scalar(select(func.count()).select_from(Member).where(Member.status == "active")) or 0
        matches = db.scalars(select(Match)).all()
        consents = db.scalars(select(Consent)).all()
        drafts = db.scalars(select(IntroDraft)).all()
        terms = {row.member_id: _terms_dict(row) for row in db.scalars(select(MemberTerms)).all()}
        state_counts = {"proposed": 0, "reviewed": 0, "ready": 0, "drafted": 0, "declined": 0, "withdrawn": 0}
        for row in matches:
            match = _match_dict(row)
            state = match_state(
                match,
                [_consent_dict(c) for c in consents if c.match_id == row.id],
                terms,
                next((_draft_dict(d) for d in drafts if d.match_id == row.id and d.status == "active"), None),
            )
            state_counts[state] = state_counts.get(state, 0) + 1
        active_drafts = sum(1 for d in drafts if d.status == "active")
        unlocked = 0
        for row in matches:
            match = _match_dict(row)
            if can_generate_draft(match, [_consent_dict(c) for c in consents if c.match_id == row.id], terms):
                unlocked += 1
        return {
            "members": members,
            "active_members": active_members,
            "matches": len(matches),
            "proposed": state_counts["proposed"],
            "reviewed": state_counts["reviewed"],
            "ready": state_counts["ready"],
            "drafted": state_counts["drafted"],
            "pending": state_counts["proposed"] + state_counts["reviewed"],
            "declined": state_counts["declined"],
            "withdrawn": state_counts["withdrawn"],
            "active_drafts": active_drafts,
            "contact_unlocked": unlocked,
        }


# ---------------------------------------------------------------------------
# 旧版 records 存储


class ReviewConflict(RevisionConflict):
    """复核备忘录已被其他会话保存；带上当前版本回填。"""

    def __init__(self, current: int) -> None:
        super().__init__(f"复核备忘录已被修改，当前版本为 {current}")
        self.current = current


class SqlStore:
    def save(self, kind: str, status: str, fields: dict[str, Any], result: dict[str, Any], record_id: str) -> str:
        with SessionLocal.begin() as db:
            db.add(
                Record(
                    id=record_id,
                    kind=kind,
                    status=status,
                    fields=fields,
                    result=result,
                    created_at=now_iso(),
                    updated_at=now_iso(),
                )
            )
        return record_id

    def get(self, record_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Record, record_id)
            if row is None:
                return None
            return {
                "id": row.id,
                "kind": row.kind,
                "status": row.status,
                "fields": row.fields,
                "result": row.result,
                "created_at": row.created_at,
            }

    def list(self, kind: str, limit: int = 20) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(
                select(Record).where(Record.kind == kind).order_by(Record.created_at.desc()).limit(limit)
            ).all()
            return [
                {
                    "id": row.id,
                    "status": row.status,
                    "summary": row.result.get("summary", ""),
                    "created_at": row.created_at,
                }
                for row in rows
            ]

    def save_review(self, result: dict[str, Any]) -> str:
        review_id = result.get("review_id") or f"RV-{uuid4().hex[:8].upper()}"
        result["review_id"] = review_id
        result["revision"] = 1
        fields = {"source_match_id": result.get("source_match_id", "")}
        with SessionLocal.begin() as db:
            if db.get(Record, review_id) is not None:
                return review_id
            db.add(Record(id=review_id, kind="intro-review", status="ok", fields=fields, result=result))
        return review_id

    def get_review(self, review_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            row = db.get(Record, review_id)
            if row is None or row.kind != "intro-review":
                return None
            result = dict(row.result or {})
            result["revision"] = int(result.get("revision", 1))
            return {
                "id": row.id,
                "fields": row.fields,
                "result": result,
                "revision": result["revision"],
                "created_at": row.created_at,
            }

    def update_review(self, review_id: str, expected_revision: int, memo_body: str, edited_at: str) -> dict[str, Any]:
        with SessionLocal.begin() as db:
            row = db.get(Record, review_id)
            if row is None or row.kind != "intro-review":
                raise NotFound("复核记录不存在")
            result = dict(row.result or {})
            current = int(result.get("revision", 1))
            if int(expected_revision) != current:
                raise ReviewConflict(current)
            memo = dict(result.get("memo") or {})
            memo["body"] = memo_body
            memo["edited_at"] = edited_at
            result["memo"] = memo
            result["revision"] = current + 1
            changed = cast(CursorResult[Any], db.execute(
                update(Record)
                .where(
                    Record.id == review_id,
                    Record.kind == "intro-review",
                    Record.result["revision"].as_integer() == current,
                )
                .values(result=result, updated_at=now_iso())
            ))
            if changed.rowcount != 1:
                fresh_row = db.get(Record, review_id)
                latest = int(dict(fresh_row.result or {}).get("revision", 1)) if fresh_row is not None else current
                raise ReviewConflict(latest)
        fresh = self.get_review(review_id)
        if fresh is None:
            raise NotFound("复核记录不存在")
        return fresh


store = SqlStore()
