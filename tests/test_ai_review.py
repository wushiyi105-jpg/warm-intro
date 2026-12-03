"""AI 引荐配对复核：上下文隔离、风险下限、工具轨迹与 Web 存取/冲突/导出。"""

import json
from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from warm_intro.adapters import db
from warm_intro.app import service
from warm_intro.app.ai_review import build_context, run_review
from warm_intro.iface import web
from warm_intro.iface.settings_store import SettingsStore


def _fp() -> str:
    from warm_intro.iface import web
    return web.review_task.config_fingerprint(web.settings_store.ai_config() or {})


class FakeReviewModel:
    """按上下文驱动规划；不触网，返回符合约定的判断/解释/备忘录。"""

    def plan_trace(self, context: dict, history: list[dict]) -> dict:
        tools = [step["tool"] for step in history]
        if "pending_consents" not in tools and context["counts"]["pending"]:
            return {"action": "pending_consents", "args": {}, "reason": "有待回应一方"}
        if "member_context" not in tools and context["members"]:
            first = context["members"][0]
            return {
                "action": "member_context",
                "args": {"member_id": first["member_id"]},
                "reason": "核对一方公开意向",
            }
        if "intro_basis" not in tools:
            return {"action": "intro_basis", "args": {}, "reason": "核对引荐依据"}
        return {"action": "finish", "args": {}, "reason": "资料足够"}

    def judge_trace(self, context: dict, history: list[dict]) -> dict:
        counts = context["counts"]
        severity = "high" if counts["closed"] else "medium" if counts["pending"] else "none"
        categories: list[str] = []
        if counts["pending"]:
            categories.append("意愿待回应")
        if counts["closed"]:
            categories.append("拒绝或撤回")
        return {
            "severity": severity,
            "categories": categories,
            "rationale": f"{counts['yes']} 方同意，{counts['pending']} 方待回应，{counts['closed']} 方拒绝或撤回。",
            "citations": [
                {"source": "summary", "label": "配对摘要", "value": context["match"]["state_label"]},
                {"source": "metric:待回应", "label": "待回应", "value": str(counts["pending"])},
            ],
            "uncertainties": [],
        }

    def explain_trace(self, context: dict, history: list[dict], judgment: dict) -> dict:
        return {
            "summary": "按公开意向与意愿记录复核本次配对。",
            "points": ["领域层已统计同意、待回应和拒绝/撤回情况。"],
            "citations": [{"source": "summary", "label": "配对摘要", "value": context["match"]["state_label"]}],
            "uncertainty": "",
        }

    def generate_memo(self, context: dict, history: list[dict], judgment: dict, explanation: dict) -> dict:
        return {
            "title": f"引荐处置备忘录 · {context['match']['id']}",
            "body": "当前配对状态见双方意向。\n引荐前先取得双方明确意愿。",
            "citations": [],
        }


def test_context_excludes_contact_fields():
    context = build_context(service.get_match_card("W-003"))
    serialized = json.dumps(context, ensure_ascii=False)
    assert "chenhe@example.com" not in serialized
    assert "xuzhi@example.com" not in serialized
    assert "13800001003" not in serialized
    assert "13800001004" not in serialized
    assert context["counts"]["pending"] == 1
    assert context["counts"]["closed"] == 0
    for member in context["members"]:
        assert "email" not in member
        assert "phone" not in member


def test_pending_branch_floor_medium_and_trace_reads_tools():
    result = run_review(service.get_match_card("W-003"), FakeReviewModel(), "fake-model")
    assert result["judgment"]["severity"] == "medium"
    tools = [step["tool"] for step in result["tool_trace"]]
    assert tools[0] == "match_context"
    assert "pending_consents" in tools
    assert "member_context" in tools
    assert "intro_basis" in tools
    assert result["stop_reason"] == "finished"
    assert "复核边界" in result["memo"]["body"]


def test_closed_branch_floor_high():
    result = run_review(service.get_match_card("W-001"), FakeReviewModel(), "fake-model")
    assert result["judgment"]["severity"] == "high"
    assert result["counts"]["closed"] == 1


def test_clean_branch_stays_none():
    result = run_review(service.get_match_card("W-002"), FakeReviewModel(), "fake-model")
    assert result["judgment"]["severity"] == "none"
    assert result["counts"]["pending"] == 0
    assert result["counts"]["closed"] == 0
    assert result["judgment"]["citations"]


def _client(tmp_path, monkeypatch):
    store = SettingsStore(tmp_path / "settings.json")
    store.save_ai("https://example.com/v1", "fake-model", "sk-test-1234")
    monkeypatch.setattr(web, "settings_store", store)
    monkeypatch.setattr(web, "build_model_client", lambda config: FakeReviewModel())
    return TestClient(web.app, follow_redirects=False)


def test_web_review_flow_save_conflict_recover_and_export(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)

    consent = client.get("/app/matches/W-003/ai-review")
    assert consent.status_code == 200
    assert "开始 AI 复核" in consent.text

    launched = client.post("/app/matches/W-003/ai-review", data={"confirm": "yes", "config_fingerprint": _fp()})
    assert launched.status_code == 303, launched.text
    review_id = launched.headers["location"].rsplit("/", 1)[-1]

    page = client.get(f"/app/reviews/{review_id}")
    assert page.status_code == 200
    assert "引荐处置备忘录" in page.text
    assert "待回应" in page.text

    saved = client.post(f"/app/reviews/{review_id}/memo", data={"revision": "1", "memo_body": "已核对的备忘录正文。"})
    assert saved.status_code == 200, saved.text
    assert "备忘录已保存" in saved.text

    stale = client.post(f"/app/reviews/{review_id}/memo", data={"revision": "1", "memo_body": "保留输入的冲突正文。"})
    assert stale.status_code == 409
    assert "保留输入的冲突正文。" in stale.text
    assert "第 2 版" in stale.text

    recovered = client.post(
        f"/app/reviews/{review_id}/memo", data={"revision": "2", "memo_body": "恢复后重新保存的正文。"}
    )
    assert recovered.status_code == 200

    markdown = client.get(f"/app/reviews/{review_id}.md")
    assert markdown.status_code == 200
    assert "引荐处置备忘录" in markdown.text
    assert "恢复后重新保存的正文。" in markdown.text
    assert "W-003" in markdown.text


class ObservationPlanner(FakeReviewModel):
    """同一个决策器，只读上一步工具 observation 决定下一步。"""

    def plan_trace(self, context: dict, history: list[dict]) -> dict:
        observation = history[-1].get("result") or {}
        counts = observation.get("counts") or {}
        if counts.get("pending"):
            return {"action": "pending_consents", "args": {}, "reason": "先看待回应一方"}
        return {"action": "finish", "args": {}, "reason": "没有待回应一方"}


def test_same_planner_changes_action_when_observation_changes():
    pending = run_review(service.get_match_card("W-003"), ObservationPlanner(), "fake-model")
    clean = run_review(service.get_match_card("W-002"), ObservationPlanner(), "fake-model")
    pending_tools = [step["tool"] for step in pending["tool_trace"]]
    clean_tools = [step["tool"] for step in clean["tool_trace"]]
    assert pending_tools[:2] == ["match_context", "pending_consents"]
    assert clean_tools[:2] == ["match_context", "finish"]
    assert pending_tools != clean_tools


class FeedbackModel(FakeReviewModel):
    """同一配对里按上一步工具的真实返回或错误改选动作。"""

    def plan_trace(self, context, history):
        last = history[-1]
        if last["tool"] == "match_context":
            return {"action": "pending_consents", "args": {}, "reason": "先读待回应意愿"}
        if last["tool"] == "pending_consents":
            if last.get("error"):
                return {"action": "intro_basis", "args": {}, "reason": "意愿清单读取失败，改看引荐依据"}
            pending = last.get("result", {}).get("pending") or []
            if pending:
                return {
                    "action": "member_context",
                    "args": {"member_id": pending[0]["member_id"]},
                    "reason": "读到未回应成员，核对第一位",
                }
            return {"action": "intro_basis", "args": {}, "reason": "工具返回无待回应，改看引荐依据"}
        return {"action": "finish", "args": {}, "reason": "资料足够"}


def test_same_planner_branches_on_controlled_tool_result(monkeypatch):
    import warm_intro.app.ai_review as review_mod

    card = service.get_match_card("W-003")
    real = review_mod.execute_tool
    mode = {"value": "dirty"}

    def controlled(name, args, context):
        if name == "pending_consents":
            if mode["value"] == "error":
                raise review_mod.ReviewError("意愿清单暂时不可读")
            if mode["value"] == "clean":
                return {"pending": [], "count": 0, "summary": "双方都已给出意愿。"}
        return real(name, args, context)

    monkeypatch.setattr(review_mod, "execute_tool", controlled)
    model = FeedbackModel()

    dirty = run_review(card, model, "fake-model")
    assert dirty["tool_trace"][1]["tool"] == "pending_consents"
    assert dirty["tool_trace"][2]["tool"] == "member_context"
    assert dirty["tool_trace"][2]["args"]["member_id"] == dirty["tool_trace"][1]["result"]["pending"][0]["member_id"]

    mode["value"] = "clean"
    clean = run_review(card, model, "fake-model")
    assert clean["tool_trace"][1]["result"]["count"] == 0
    assert clean["tool_trace"][2]["tool"] == "intro_basis"

    mode["value"] = "error"
    failed = run_review(card, model, "fake-model")
    assert "不可读" in failed["tool_trace"][1]["error"]
    assert failed["tool_trace"][2]["tool"] == "intro_basis"

def test_concurrent_memo_save_same_revision_only_one_wins():
    review_id = db.store.save_review({"source_match_id": "m", "memo": {"title": "t", "body": "b"}})

    def save(body: str) -> str:
        try:
            db.store.update_review(review_id, 1, body, "2026-12-03T00:00:00+00:00")
            return "ok"
        except db.ReviewConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ["first", "second"]))
    assert sorted(results) == ["conflict", "ok"]
    latest = db.store.get_review(review_id)
    assert latest is not None
    assert latest["revision"] == 2
    assert latest["result"]["memo"]["body"] in ("first", "second")
