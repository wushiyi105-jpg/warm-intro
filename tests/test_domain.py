import pytest

from warm_intro.domain._base import DomainError
from warm_intro.domain.intro import (
    build_draft_body,
    can_generate_draft,
    contact_block,
    mask_email,
    mask_phone,
    match_state,
    quote_for_tag,
    shared_rationale,
    shared_topics,
    validate_member,
)


def _members():
    a = {
        "id": "M-001",
        "name": "林岚",
        "role": "品牌设计师",
        "organization": "岚野设计",
        "email": "linlan@example.com",
        "phone": "13800001001",
    }
    b = {
        "id": "M-002",
        "name": "周沐",
        "role": "活动空间主理人",
        "organization": "桥下空间",
        "email": "zhoumu@example.com",
        "phone": "13800001002",
    }
    ta = {
        "member_id": "M-001",
        "offers_text": "我可以做品牌设计，也接包装视觉。",
        "needs_text": "想找活动场地，也需要产品摄影。",
        "offer_tags": ["品牌设计", "包装视觉"],
        "need_tags": ["活动场地", "产品摄影"],
        "status": "active",
    }
    tb = {
        "member_id": "M-002",
        "offers_text": "桥下空间可承接活动场地，也提供场地布置。",
        "needs_text": "正在找品牌设计，最好懂活动策划。",
        "offer_tags": ["活动场地", "场地布置"],
        "need_tags": ["品牌设计", "活动策划"],
        "status": "active",
    }
    return a, b, ta, tb


def test_shared_rationale_quotes_both_sides():
    a, b, ta, tb = _members()
    reasons = shared_rationale(a, ta, b, tb)
    topics = shared_topics(reasons)
    assert topics == ["品牌设计", "活动场地"]
    brand = reasons[0]
    assert brand["provider_name"] == "林岚"
    assert "品牌设计" in brand["provider_quote"]
    assert "正在找品牌设计" in brand["seeker_quote"]


def test_contact_block_requires_both_yes():
    a, b, ta, tb = _members()
    match = {"id": "W-001", "status": "reviewed", "member_a_id": a["id"], "member_b_id": b["id"]}
    terms = {a["id"]: ta, b["id"]: tb}
    assert not can_generate_draft(
        match, [{"member_id": a["id"], "status": "yes"}, {"member_id": b["id"], "status": "pending"}], terms
    )
    assert (
        contact_block(
            match, a, b, [{"member_id": a["id"], "status": "yes"}, {"member_id": b["id"], "status": "pending"}], terms
        )
        == ""
    )
    both = [{"member_id": a["id"], "status": "yes"}, {"member_id": b["id"], "status": "yes"}]
    assert can_generate_draft(match, both, terms)
    block = contact_block(match, a, b, both, terms)
    assert "linlan@example.com" in block
    assert "zhoumu@example.com" in block


def test_withdrawn_terms_block_contact_and_draft():
    a, b, ta, tb = _members()
    tb = {**tb, "status": "withdrawn"}
    match = {"id": "W-001", "status": "reviewed", "member_a_id": a["id"], "member_b_id": b["id"]}
    terms = {a["id"]: ta, b["id"]: tb}
    both = [{"member_id": a["id"], "status": "yes"}, {"member_id": b["id"], "status": "yes"}]
    assert match_state(match, both, terms) == "withdrawn"
    assert not can_generate_draft(match, both, terms)
    assert contact_block(match, a, b, both, terms) == ""


def test_draft_body_quotes_and_never_contains_contacts():
    a, b, ta, tb = _members()
    match = {"id": "W-001", "status": "reviewed", "member_a_id": a["id"], "member_b_id": b["id"]}
    consents = [{"member_id": a["id"], "status": "yes"}, {"member_id": b["id"], "status": "yes"}]
    body = build_draft_body(match, a, b, ta, tb, consents)
    assert "我可以做品牌设计" in body
    assert "正在找品牌设计" in body
    assert "linlan@example.com" not in body
    assert "13800001001" not in body


def test_mask_and_tag_validation():
    assert mask_email("linlan@example.com") == "l***@example.com"
    assert mask_phone("13800001001") == "138****1001"
    valid = validate_member(
        {
            "name": "林岚",
            "role": "设计师",
            "email": "linlan@example.com",
            "offers_text": "我可以做品牌设计。",
            "needs_text": "想找活动场地。",
            "offer_tags": ["品牌设计"],
            "need_tags": ["活动场地"],
        }
    )
    assert valid["name"] == "林岚"
    with pytest.raises(DomainError, match="未登记的标签"):
        validate_member(
            {
                "name": "林岚",
                "email": "linlan@example.com",
                "offers_text": "做设计",
                "needs_text": "找场地",
                "offer_tags": "设计",
                "need_tags": ["活动场地"],
            }
        )
    with pytest.raises(DomainError, match="至少留一种联系方式"):
        validate_member(
            {
                "name": "林岚",
                "offers_text": "做设计",
                "needs_text": "找场地",
                "offer_tags": ["品牌设计"],
                "need_tags": ["活动场地"],
            }
        )


def test_quote_uses_sentence_with_tag():
    assert quote_for_tag("我可以做品牌设计，也接包装视觉。", "品牌设计") == "我可以做品牌设计"
