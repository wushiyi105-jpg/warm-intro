import re

from warm_intro.iface import web
from warm_intro.iface.config import PRODUCT
from warm_intro.iface.settings_store import SettingsStore
from warm_intro.ports.model_client import ModelError


def _fp() -> str:
    from warm_intro.iface import web
    return web.review_task.config_fingerprint(web.settings_store.ai_config() or {})


def test_landing_workbench_and_member_pages(client):
    home = client.get("/")
    assert home.status_code == 200
    assert "Warm Intro" in home.text
    assert "真实样例" in home.text
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {
        "status": "ok",
        "version": PRODUCT["version"],
        "members": 8,
        "matches": 5,
        "drafts": 1,
        "contact_unlocked": 1,
    }
    assert "先看共同议题" in client.get("/app").text
    assert client.get("/app/members").status_code == 200
    assert client.get("/app/matches").status_code == 200
    assert client.get("/app/drafts").status_code == 200
    assert client.get("/app/exports").status_code == 200
    assert client.get("/app/settings").status_code == 200
    assert client.get("/help").status_code == 200


def test_contact_is_masked_until_both_yes(client):
    page = client.get("/app").text
    assert "linlan@example.com" not in page
    assert "xuzhi@example.com" not in page
    m1 = client.get("/app/members/M-001").text
    assert "linlan@example.com" not in m1
    assert "l***@example.com" in m1
    members = client.get("/app/members").text
    assert "chenhe@example.com" not in members
    assert "xuzhi@example.com" not in members
    assert "有有效引荐稿" in members
    assert "联系方式已解锁" not in members
    for member_id in ("M-003", "M-004"):
        detail = client.get(f"/app/members/{member_id}").text
        assert "chenhe@example.com" not in detail
        assert "xuzhi@example.com" not in detail
    declined = client.get("/app/matches/W-001").text
    assert "linlan@example.com" not in declined
    assert "zhoumu@example.com" not in declined
    withdrawn = client.get("/app/matches/W-004").text
    assert "fangzhi@example.com" not in withdrawn
    pending = client.get("/app/matches/W-003").text
    assert "tangning@example.com" not in pending
    assert "guyan@example.com" not in pending
    ready = client.get("/app/matches/W-002").text
    assert "xuzhi@example.com" not in ready
    assert "chenhe@example.com" not in ready
    draft = client.get("/app/drafts/D-001").text
    assert "xuzhi@example.com" in draft
    assert "chenhe@example.com" in draft


def test_member_create_validation_and_success(client):
    response = client.post(
        "/app/members",
        data={
            "name": "顾南",
            "role": "活动策划",
            "organization": "南岸",
            "email": "bad-email",
            "phone": "",
            "offers_text": "做活动策划。",
            "needs_text": "找场地。",
            "offer_tags": ["活动策划"],
            "need_tags": ["场地布置"],
        },
    )
    assert response.status_code == 400
    assert "邮箱格式不正确" in response.text
    response = client.post(
        "/app/members",
        data={
            "name": "顾南",
            "role": "活动策划",
            "organization": "南岸",
            "email": "gunnan@example.com",
            "phone": "13800001009",
            "offers_text": "我可以做活动策划。",
            "needs_text": "想找场地布置。",
            "offer_tags": "活动策划",
            "need_tags": "场地布置",
            "contact_note": "下午方便",
            "source_note": "成员自填",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/app/members/M-")
    assert "顾南" in client.get(location).text


def test_review_consent_and_draft_flow(client):
    page = client.get("/app/matches/W-005")
    assert "先复核这一对" in page.text
    reviewed = client.post(
        "/app/matches/W-005/review",
        data={
            "base_revision": "1",
            "note": "两项服务正好互补",
        },
        follow_redirects=False,
    )
    assert reviewed.status_code == 303
    detail = client.get("/app/matches/W-005")
    assert "双方意愿" in detail.text
    yes_a = client.post(
        "/app/matches/W-005/consent",
        data={
            "base_revision": "2",
            "member_id": "M-002",
            "status": "yes",
            "note": "愿意聊",
        },
        follow_redirects=False,
    )
    assert yes_a.status_code == 303
    yes_b = client.post(
        "/app/matches/W-005/consent",
        data={
            "base_revision": "3",
            "member_id": "M-003",
            "status": "yes",
            "note": "可以约下周",
        },
        follow_redirects=False,
    )
    assert yes_b.status_code == 303
    ready = client.get("/app/matches/W-005")
    assert "双方都同意了" in ready.text
    created = client.post("/app/matches/W-005/draft", follow_redirects=False)
    assert created.status_code == 303
    draft_url = created.headers["location"]
    draft = client.get(draft_url)
    assert draft.status_code == 200
    assert "zhoumu@example.com" in draft.text
    assert "chenhe@example.com" in draft.text


def test_stale_revision_returns_409(client):
    first = client.post(
        "/app/matches/W-005/review",
        data={
            "base_revision": "1",
            "note": "第一次",
        },
        follow_redirects=False,
    )
    assert first.status_code == 303
    stale = client.post(
        "/app/matches/W-005/review",
        data={
            "base_revision": "1",
            "note": "旧页面",
        },
    )
    assert stale.status_code == 409
    assert "当前版本为 2" in stale.text


def test_decline_and_404(client):
    assert (
        client.post(
            "/app/matches/W-005/decline",
            data={
                "base_revision": "1",
                "note": "暂时不合适",
            },
            follow_redirects=False,
        ).status_code
        == 303
    )
    page = client.get("/app/matches/W-005")
    assert "已拒绝" in page.text
    assert client.get("/app/matches/NOPE").status_code == 404
    assert client.get("/app/members/NOPE").status_code == 404


def test_withdraw_member_closes_matches(client):
    response = client.post(
        "/app/members/M-005/withdraw",
        data={
            "base_revision": "1",
            "note": "近期不接新合作",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    page = client.get("/app/matches/W-003")
    assert "已撤回" in page.text
    assert "tangning@example.com" not in page.text


def test_legacy_csv_entry_and_exports(client):
    response = client.post("/app/run", data=PRODUCT["sample"], follow_redirects=False)
    assert response.status_code == 303
    url = response.headers["location"]
    assert client.get(url).status_code == 200
    assert client.get(url + ".csv").status_code == 200
    assert client.get(url + ".md").status_code == 200
    assert client.get("/app/exports/intro-queue.csv").status_code == 200
    assert client.get("/app/exports/warm-intro-pack.zip").status_code == 200
    assert client.get("/app/exports/check.json").status_code == 200
    assert client.get("/app/exports/nope.csv").status_code == 404


class FakeModel:
    def __init__(self):
        self.seen = []

    def propose_fields(self, text: str, task: str = "terms"):
        assert text.strip()
        self.seen.append((text, task))
        if task == "intro":
            return {
                "fields": {"subject": "把品牌故事和产品拍摄接上", "body": "这是一版基于双方原话的引荐草稿。"},
                "missing": [],
                "notes": [],
            }
        return {
            "fields": {
                "name": "顾南",
                "role": "活动策划",
                "organization": "南岸",
                "offers_text": "我可以做活动策划。",
                "needs_text": "想找场地布置。",
                "offer_tags": ["活动策划"],
                "need_tags": ["场地布置"],
            },
            "missing": [],
            "notes": [],
        }

    def test_connection(self):
        return None


class FailingModel:
    def propose_fields(self, text: str, task: str = "terms"):
        raise ModelError("timeout", "模型请求超过 20 秒")

    def test_connection(self):
        raise ModelError("http", "Key 无效或没有权限")


def test_unconfigured_assistant_does_not_pretend(tmp_path, monkeypatch, client):
    monkeypatch.setattr(web, "settings_store", SettingsStore(tmp_path / "settings.json"))
    text = "没有模型也不能假装成功"
    response = client.post("/app/assistant", data={"text": text, "task": "terms"})
    assert response.status_code == 200
    assert "尚未保存完整的 Base URL" in response.text
    assert text in response.text
    assert "带着草稿去登记成员" not in response.text


def test_ai_failure_keeps_text(tmp_path, monkeypatch, client):
    store = SettingsStore(tmp_path / "settings.json")
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    monkeypatch.setattr(web, "build_model_client", lambda config: FailingModel())
    text = "这是一段不能丢的原文"
    preview = client.post("/app/assistant/preview", data={"text": text, "task": "terms"})
    assert preview.status_code == 200
    assert "发送预览" in preview.text
    response = client.post("/app/assistant", data={"text": text, "task": "terms", "confirm": "yes", "config_fingerprint": _fp()})
    assert response.status_code == 200
    assert text in response.text
    assert "模型请求超过 20 秒" in response.text


def test_ai_terms_preview_and_apply(tmp_path, monkeypatch, client):
    store = SettingsStore(tmp_path / "settings.json")
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    model = FakeModel()
    monkeypatch.setattr(web, "build_model_client", lambda config: model)
    preview = client.post("/app/assistant/preview", data={"text": "顾南的原文", "task": "terms"})
    assert preview.status_code == 200
    assert "发送预览" in preview.text
    assert "TASK=terms" in preview.text
    response = client.post("/app/assistant", data={"text": "顾南的原文", "task": "terms", "confirm": "yes", "config_fingerprint": _fp()})
    assert response.status_code == 200
    assert "待确认" in response.text
    assert "带着草稿去登记成员" in response.text
    assert model.seen and model.seen[0][1] == "terms"
    match = re.search(r'action="/app/assistant/(A-[A-Z0-9]+)/apply"', response.text)
    assert match, response.text
    applied = client.post(f"/app/assistant/{match.group(1)}/apply", follow_redirects=False)
    assert applied.status_code == 303
    assert applied.headers["location"].startswith("/app/members/new?draft=")
    form = client.get(applied.headers["location"])
    assert "顾南" in form.text


def test_ai_intro_preview_and_apply(tmp_path, monkeypatch, client):
    store = SettingsStore(tmp_path / "settings.json")
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    model = FakeModel()
    monkeypatch.setattr(web, "build_model_client", lambda config: model)
    preview = client.post("/app/assistant/preview", data={"task": "intro", "match_id": "W-002"})
    assert preview.status_code == 200
    assert "发送预览" in preview.text
    assert "TASK=intro" in preview.text
    response = client.post("/app/assistant", data={"task": "intro", "match_id": "W-002", "confirm": "yes", "config_fingerprint": _fp()})
    assert response.status_code == 200
    assert "确认措辞" in response.text
    assert model.seen and model.seen[0][1] == "intro"
    match = re.search(r'action="/app/assistant/(A-[A-Z0-9]+)/apply"', response.text)
    assert match, response.text
    applied = client.post(f"/app/assistant/{match.group(1)}/apply", follow_redirects=False)
    assert applied.status_code == 303
    draft = client.get(applied.headers["location"])
    assert "这是一版基于双方原话的引荐草稿" in draft.text
    assert "xuzhi@example.com" in draft.text


def test_assistant_preview_redacts_contacts_and_private_text(tmp_path, monkeypatch, client):
    store = SettingsStore(tmp_path / "settings.json")
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    model = FakeModel()
    monkeypatch.setattr(web, "build_model_client", lambda config: model)
    text = "我是顾南，电话 13800001001，邮箱 gu@example.com。\n私有特征：只在周六下午核验。\n想找场地布置。"
    preview = client.post(
        "/app/assistant/preview",
        data={
            "text": text,
            "task": "terms",
            "private_text": "内部备注",
            "contact_text": "微信 abc12345",
        },
    )
    assert preview.status_code == 200
    assert "13800001001" not in preview.text
    assert "gu@example.com" not in preview.text
    assert "只在周六下午核验" not in preview.text
    assert "[已隐去手机号]" in preview.text
    assert "私有备注" in preview.text
    response = client.post(
        "/app/assistant",
        data={
            "text": text,
            "task": "terms",
            "private_text": "内部备注",
            "contact_text": "微信 abc12345",
            "confirm": "yes", "config_fingerprint": _fp(),
        },
    )
    assert response.status_code == 200
    assert model.seen
    sent = model.seen[0][0]
    assert "13800001001" not in sent
    assert "gu@example.com" not in sent
    assert "只在周六下午核验" not in sent
    assert "abc12345" not in sent
    assert "私有特征" not in sent


def test_assistant_requires_confirmation_before_model_call(tmp_path, monkeypatch, client):
    store = SettingsStore(tmp_path / "settings.json")
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    model = FakeModel()
    monkeypatch.setattr(web, "build_model_client", lambda config: model)
    response = client.post("/app/assistant", data={"text": "顾南的原文", "task": "terms"})
    assert response.status_code == 200
    assert "请先查看发送预览并勾选确认" in response.text
    assert not model.seen


def test_settings_save_persists_after_redirect(tmp_path, monkeypatch, client):
    store = SettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr(web, "settings_store", store)
    response = client.post(
        "/app/settings", data={"display_name": "引荐台值班", "unit": "城西共创社"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/app/settings?saved=1"
    saved = client.get("/app/settings?saved=1")
    assert "设置已保存。" in saved.text
    assert "引荐台值班" in saved.text
    assert "城西共创社" in saved.text
    refreshed = client.get("/app/settings")
    assert "设置已保存。" not in refreshed.text
    assert "引荐台值班" in refreshed.text
    assert "城西共创社" in refreshed.text


def test_settings_save_encrypts_key(tmp_path, monkeypatch, client):
    store = SettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr(web, "settings_store", store)

    def should_not_call(config):
        raise AssertionError("保存配置不应请求模型")

    monkeypatch.setattr(web, "build_model_client", should_not_call)
    response = client.post(
        "/app/settings/ai",
        data={
            "base_url": "https://example.com/v1",
            "model": "fake-model",
            "api_key": "sk-test-1234",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    raw = (tmp_path / "settings.json").read_text("utf-8")
    assert "sk-test-1234" not in raw
    assert "••••1234" in client.get("/app/settings/ai").text
