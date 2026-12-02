import pytest

from warm_intro.adapters import db
from warm_intro.app import service
from warm_intro.domain._base import RevisionConflict


def test_seed_shape_and_states():
    counts = db.summary_counts()
    assert counts["members"] == 8
    assert counts["matches"] == 5
    assert counts["active_drafts"] == 1
    assert counts["contact_unlocked"] == 1
    states = {row["id"]: row["state"] for row in service.all_matches()}
    assert states["W-001"] == "declined"
    assert states["W-002"] == "drafted"
    assert states["W-003"] == "reviewed"
    assert states["W-004"] == "withdrawn"


def test_seed_draft_has_contacts_but_body_store_does_not():
    draft = db.get_draft("D-001")
    assert draft is not None
    assert "linlan@example.com" not in draft["body"]
    view = service.draft_detail("D-001")
    assert view is not None
    assert view["contacts_unlocked"] is True
    assert "xuzhi@example.com" in view["full_text"]
    assert "chenhe@example.com" in view["full_text"]


def test_exports_do_not_leak_contacts_outside_active_draft():
    exports = service.build_exports()
    assert b"linlan@example.com" not in exports["files"]["intro-queue.csv"]
    assert b"xuzhi@example.com" not in exports["files"]["members.csv"]
    assert b"xuzhi@example.com" not in exports["files"]["consents.csv"]
    assert b"xuzhi@example.com" in exports["files"]["drafts/D-001.md"]
    assert exports["check"]["contact_unlocked_matches"] == 1
    assert exports["pack"]


def test_exports_are_deterministic():
    first = service.build_exports()
    second = service.build_exports()
    assert first["pack"] == second["pack"]
    assert first["hashes"] == second["hashes"]


def test_scan_is_idempotent_after_first_scan():
    assert db.scan_candidates() >= 0
    assert db.scan_candidates() == 0


def test_review_uses_optimistic_revision():
    db.review_match("W-005", "可以进入征询", 1)
    with pytest.raises(RevisionConflict, match="当前版本为 2"):
        db.review_match("W-005", "旧页面再次提交", 1)


def test_consent_no_closes_match_and_contact():
    db.review_match("W-005", "候选可核验", 1)
    db.record_consent("W-005", "M-002", "no", "档期不合", 2)
    card = service.get_match_card("W-005")
    assert card is not None
    assert card["state"] == "declined"
    assert "zhoumu@example.com" not in card["a_contact"]
    assert card["a_contact"].startswith("z***@example.com")


def test_withdraw_consent_revokes_draft_and_contacts():
    db.record_consent("W-002", "M-003", "withdrawn", "个人原因撤回", 1)
    draft = db.get_draft("D-001")
    assert draft is not None
    assert draft["status"] == "revoked"
    view = service.draft_detail("D-001")
    assert view is not None
    assert view["contacts_unlocked"] is False
    assert "xuzhi@example.com" not in view["full_text"]


def test_create_member_and_update_conflict():
    member_id = db.create_member(
        {
            "name": "顾南",
            "role": "活动策划",
            "organization": "南岸",
            "email": "gunnan@example.com",
            "phone": "13800001009",
            "offers_text": "我可以做活动策划。",
            "needs_text": "想找场地布置。",
            "offer_tags": "活动策划",
            "need_tags": "场地布置",
        }
    )
    assert member_id == "M-009"
    terms = db.get_terms(member_id)
    assert terms and terms["revision"] == 1
    db.update_member(
        member_id,
        {
            "name": "顾南",
            "role": "活动策划",
            "organization": "南岸",
            "email": "gunnan@example.com",
            "phone": "13800001009",
            "offers_text": "我可以做活动策划和现场执行。",
            "needs_text": "想找场地布置。",
            "offer_tags": "活动策划",
            "need_tags": "场地布置",
        },
        1,
    )
    with pytest.raises(RevisionConflict):
        db.update_member(
            member_id,
            {
                "name": "顾南",
                "role": "活动策划",
                "organization": "南岸",
                "email": "gunnan@example.com",
                "phone": "13800001009",
                "offers_text": "旧页面",
                "needs_text": "想找场地布置。",
                "offer_tags": "活动策划",
                "need_tags": "场地布置",
            },
            1,
        )
