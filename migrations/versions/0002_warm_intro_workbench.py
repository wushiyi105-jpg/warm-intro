"""warm intro workbench tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01 10:00:00+08:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "members",
        sa.Column("id", sa.String(length=12), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("role", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("organization", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("email", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("phone", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("contact_note", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_members_name", "members", ["name"])
    op.create_index("ix_members_status", "members", ["status"])

    op.create_table(
        "member_terms",
        sa.Column("id", sa.String(length=12), primary_key=True),
        sa.Column("member_id", sa.String(length=12), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("offers_text", sa.Text(), nullable=False),
        sa.Column("needs_text", sa.Text(), nullable=False),
        sa.Column("offer_tags", sa.JSON(), nullable=False),
        sa.Column("need_tags", sa.JSON(), nullable=False),
        sa.Column("source_note", sa.String(length=200), nullable=False, server_default="成员自填"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
        sa.UniqueConstraint("member_id", name="uq_member_terms_member_id"),
    )
    op.create_index("ix_member_terms_member_id", "member_terms", ["member_id"])
    op.create_index("ix_member_terms_status", "member_terms", ["status"])

    op.create_table(
        "introduction_requests",
        sa.Column("id", sa.String(length=12), primary_key=True),
        sa.Column("member_id", sa.String(length=12), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_introduction_requests_member_id", "introduction_requests", ["member_id"])
    op.create_index("ix_introduction_requests_status", "introduction_requests", ["status"])

    op.create_table(
        "matches",
        sa.Column("id", sa.String(length=12), primary_key=True),
        sa.Column("request_id", sa.String(length=12), nullable=True),
        sa.Column("member_a_id", sa.String(length=12), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("member_b_id", sa.String(length=12), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("shared_topics", sa.JSON(), nullable=False),
        sa.Column("rationale", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="proposed"),
        sa.Column("review_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
        sa.Column("reviewed_at", sa.String(length=40), nullable=False, server_default=""),
    )
    op.create_index("ix_matches_request_id", "matches", ["request_id"])
    op.create_index("ix_matches_member_a_id", "matches", ["member_a_id"])
    op.create_index("ix_matches_member_b_id", "matches", ["member_b_id"])
    op.create_index("ix_matches_status", "matches", ["status"])

    op.create_table(
        "consents",
        sa.Column("id", sa.String(length=12), primary_key=True),
        sa.Column("match_id", sa.String(length=12), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("member_id", sa.String(length=12), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("note", sa.String(length=240), nullable=False, server_default=""),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_consents_match_id", "consents", ["match_id"])
    op.create_index("ix_consents_member_id", "consents", ["member_id"])

    op.create_table(
        "consent_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("match_id", sa.String(length=12), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("member_id", sa.String(length=12), sa.ForeignKey("members.id"), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=240), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_consent_events_match_id", "consent_events", ["match_id"])
    op.create_index("ix_consent_events_member_id", "consent_events", ["member_id"])

    op.create_table(
        "intro_drafts",
        sa.Column("id", sa.String(length=12), primary_key=True),
        sa.Column("match_id", sa.String(length=12), sa.ForeignKey("matches.id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("subject", sa.String(length=180), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_intro_drafts_match_id", "intro_drafts", ["match_id"])
    op.create_index("ix_intro_drafts_status", "intro_drafts", ["status"])

    op.create_table(
        "activity_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("entity_type", sa.String(length=24), nullable=False),
        sa.Column("entity_id", sa.String(length=24), nullable=False),
        sa.Column("event", sa.String(length=48), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False, server_default=""),
        sa.Column("actor", sa.String(length=80), nullable=False, server_default="本机管理员"),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_index("ix_activity_log_entity_type", "activity_log", ["entity_type"])
    op.create_index("ix_activity_log_entity_id", "activity_log", ["entity_id"])

    op.create_table(
        "assistant_drafts",
        sa.Column("id", sa.String(length=12), primary_key=True),
        sa.Column("task", sa.String(length=24), nullable=False),
        sa.Column("target_id", sa.String(length=24), nullable=False, server_default=""),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("proposal", sa.JSON(), nullable=False),
        sa.Column("model_label", sa.String(length=80), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("applied_at", sa.String(length=40), nullable=False, server_default=""),
    )
    op.create_index("ix_assistant_drafts_task", "assistant_drafts", ["task"])


def downgrade() -> None:
    op.drop_table("assistant_drafts")
    op.drop_table("activity_log")
    op.drop_table("intro_drafts")
    op.drop_table("consent_events")
    op.drop_table("consents")
    op.drop_table("matches")
    op.drop_table("introduction_requests")
    op.drop_table("member_terms")
    op.drop_table("members")
