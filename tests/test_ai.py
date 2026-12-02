from warm_intro.app.assistant import generate_intro_draft, generate_terms_draft
from warm_intro.ports.model_client import ModelError


class FakeModel:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def propose_fields(self, text: str, task: str = "terms"):
        self.calls.append((text, task))
        return self.payload

    def test_connection(self):
        return None


def test_terms_draft_normalizes_tags_and_keeps_missing():
    model = FakeModel(
        {
            "fields": {
                "name": "顾南",
                "offers_text": "我可以做活动策划。",
                "needs_text": "想找场地布置。",
                "offer_tags": ["活动策划"],
                "need_tags": ["场地布置"],
                "email": "leak@example.com",
            }
        }
    )
    proposal = generate_terms_draft("顾南的原文", model, "fake-model")
    assert proposal["task"] == "terms"
    assert proposal["fields"]["offer_tags"] == ["活动策划"]
    assert "email" not in proposal["fields"]
    assert proposal["ready"] is True
    assert model.calls[0][1] == "terms"


def test_invalid_model_tag_goes_to_missing():
    model = FakeModel(
        {
            "fields": {
                "name": "顾南",
                "offers_text": "做活动。",
                "needs_text": "找场地。",
                "offer_tags": ["不存在的标签"],
                "need_tags": ["场地布置"],
            }
        }
    )
    proposal = generate_terms_draft("顾南的原文", model)
    assert "offer_tags" not in proposal["fields"]
    assert any("未登记的标签" in item for item in proposal["missing"])


def test_intro_draft_redacts_contacts_from_model():
    model = FakeModel(
        {
            "fields": {
                "subject": "联系 test@example.com",
                "body": "可以直接打电话 13800001001。",
            }
        }
    )
    context = {"shared_topics": ["品牌文案"], "members": [{"name": "许知"}, {"name": "陈禾"}]}
    proposal = generate_intro_draft(context, model, "fake-model")
    assert "test@example.com" not in proposal["fields"]["subject"]
    assert "13800001001" not in proposal["fields"]["body"]
    assert "[联系方式由系统按授权填入]" in proposal["fields"]["body"]


def test_empty_input_raises_model_error():
    model = FakeModel({"fields": {}})
    try:
        generate_terms_draft("  ", model)
    except ModelError as exc:
        assert exc.code == "empty_input"
    else:
        raise AssertionError("empty input should fail")


def test_terms_request_withholds_phone_email_and_private_lines():
    model = FakeModel(
        {
            "fields": {
                "name": "顾南",
                "offers_text": "做活动。",
                "needs_text": "找场地。",
                "offer_tags": ["活动策划"],
                "need_tags": ["场地布置"],
            }
        }
    )
    text = "我是顾南，电话 13800001001，邮箱 gu@example.com。\n私有特征：只接受周六。\n想找场地布置。"
    proposal = generate_terms_draft(text, model, "fake-model")
    sent = model.calls[0][0]
    assert "13800001001" not in sent
    assert "gu@example.com" not in sent
    assert "只接受周六" not in sent
    assert "[已隐去手机号]" in sent
    assert "[已隐去邮箱]" in sent
    assert proposal["sent_text"] == sent
    assert any("手机号" in item for item in proposal["withheld"])
    assert any("邮箱" in item for item in proposal["withheld"])


def test_intro_request_sanitizes_all_context_strings():
    model = FakeModel({"fields": {"subject": "合作", "body": "双方可以聊。"}})
    context = {
        "match_id": "W-099",
        "shared_topics": ["品牌文案"],
        "members": [
            {"name": "许知", "offers_text": "电话 13800001002，邮箱 a@b.com"},
            {"name": "陈禾", "needs_text": "私有特征：晚上不接电话"},
        ],
        "rationale": [{"topic": "品牌文案", "provider_quote": "微信：abcde12345"}],
    }
    proposal = generate_intro_draft(context, model, "fake-model")
    sent = model.calls[0][0]
    assert "13800001002" not in sent
    assert "a@b.com" not in sent
    assert "晚上不接电话" not in sent
    assert "abcde12345" not in sent
    assert proposal["sent_text"] == sent
    assert any("手机号" in item for item in proposal["withheld"])
    assert any("邮箱" in item for item in proposal["withheld"])
    assert any("显式私有段" in item for item in proposal["withheld"])
