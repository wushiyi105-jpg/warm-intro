"""FastAPI + Jinja 页面装配：引荐工作台、成员、配对、意愿、草稿和导出。"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from warm_intro.adapters import db
from warm_intro.adapters.model_api import OpenAICompatibleClient
from warm_intro.app import review_task, service
from warm_intro.app.ai_review import review_markdown
from warm_intro.app.assistant import (
    generate_intro_draft,
    generate_terms_draft,
    prepare_intro_input,
    prepare_terms_input,
)
from warm_intro.app.service import execute
from warm_intro.domain._base import DomainError, NotFound, RevisionConflict
from warm_intro.domain.intro import TOPIC_VOCAB
from warm_intro.domain.reconcile import DomainError as LegacyDomainError
from warm_intro.iface.config import PRODUCT
from warm_intro.iface.settings_store import SettingsError, SettingsStore
from warm_intro.ports.model_client import ModelClient, ModelError

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_PATH = ROOT / "data" / "settings.json"
SLUG = str(PRODUCT.get("slug") or "warm-intro")
settings_store = SettingsStore(SETTINGS_PATH, default_unit="城南共创社")
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
TEMPLATES.env.globals["config_fingerprint"] = (
    lambda: review_task.config_fingerprint(settings_store.ai_config() or {})
)
TEMPLATES.env.globals["current_destination"] = lambda: review_task.destination_label(settings_store.ai_config() or {})
TEMPLATES.env.globals["current_model"] = lambda: (settings_store.ai_config() or {}).get("model", "")
TEMPLATES.env.globals["p"] = PRODUCT
try:
    _dist_version = __import__("importlib.metadata", fromlist=["version"]).version
    PRODUCT["version"] = _dist_version(PRODUCT.get("slug") or PRODUCT["name"].lower())
except Exception:
    pass

LEGACY_FIELDS: list[dict[str, Any]] = [
    {"name": "members", "label": "成员（id,name,offers,needs,contact）", "rows": 10},
    {"name": "consents", "label": "同意（pair,side,status）", "rows": 8},
]
LEGACY_SAMPLE = {
    "members": "id,name,offers,needs,contact\nM1,阿岚,品牌设计,找场地,m1@example.com\nM2,小何,活动场地,找设计,m2@example.com\nM3,老周,摄影,找文案,m3@example.com\nM4,小林,文案,找摄影,m4@example.com",
    "consents": "pair,side,status\nM1-M2,M1,yes\nM1-M2,M2,no\nM4-M3,M4,yes\nM4-M3,M3,yes",
}

app = FastAPI(title=str(PRODUCT["name"]))
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
db.init_db()


@app.get("/health")
def health() -> dict[str, Any]:
    """容器与 CI 的健康检查：版本和种子计数必须可核对。"""
    counts = db.summary_counts()
    return {
        "status": "ok",
        "version": PRODUCT["version"],
        "members": counts["members"],
        "matches": counts["matches"],
        "drafts": counts["active_drafts"],
        "contact_unlocked": counts["contact_unlocked"],
    }


def load_settings() -> dict[str, Any]:
    return settings_store.read()


def build_model_client(config: dict[str, str]) -> ModelClient:
    return OpenAICompatibleClient(
        config["base_url"],
        config["model"],
        config["api_key"],
        ROOT / "prompts" / f"{SLUG}_extract.md",
    )


def _page(
    request: Request, template: str, context: dict[str, Any] | None = None, status_code: int = 200
) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(request, template, context or {}, status_code=status_code)


def _conflict(request: Request, exc: RevisionConflict, back: str) -> HTMLResponse:
    return _page(request, "409.html", {"message": str(exc), "back": back}, status_code=409)


async def _member_values(request: Request) -> dict[str, Any]:
    form = await request.form()
    return {
        "name": str(form.get("name", "")),
        "role": str(form.get("role", "")),
        "organization": str(form.get("organization", "")),
        "email": str(form.get("email", "")),
        "phone": str(form.get("phone", "")),
        "contact_note": str(form.get("contact_note", "")),
        "offers_text": str(form.get("offers_text", "")),
        "needs_text": str(form.get("needs_text", "")),
        "offer_tags": form.getlist("offer_tags"),
        "need_tags": form.getlist("need_tags"),
        "source_note": str(form.get("source_note", "成员自填")),
    }


def _base_revision(value: str) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError) as exc:
        raise DomainError("版本号无效，请刷新页面") from exc


def _assistant_context(match: dict[str, Any]) -> dict[str, Any]:
    """给模型的上下文只有公开议题和双方原话，没有邮箱、电话或掩码。"""
    a, b = match["a"], match["b"]
    return {
        "match_id": match["id"],
        "shared_topics": match.get("shared_topics", []),
        "members": [
            {
                "name": a.get("name"),
                "role": a.get("role"),
                "organization": a.get("organization"),
                "offers_text": match["ta"].get("offers_text"),
                "needs_text": match["ta"].get("needs_text"),
            },
            {
                "name": b.get("name"),
                "role": b.get("role"),
                "organization": b.get("organization"),
                "offers_text": match["tb"].get("offers_text"),
                "needs_text": match["tb"].get("needs_text"),
            },
        ],
        "rationale": match.get("rationale", []),
    }


def _assistant_page_context(
    task: str, text: str, member_id: str, match_id: str, private_text: str = "", contact_text: str = ""
) -> dict[str, Any]:
    task = "intro" if task == "intro" else "terms"
    return {
        "ai": settings_store.ai_view(),
        "text": text,
        "proposal": None,
        "draft_id": "",
        "error": "",
        "task": task,
        "member_id": member_id,
        "match_id": match_id,
        "members": service.member_cards(),
        "matches": service.all_matches(),
        "preview": None,
        "withheld": [],
        "private_text": private_text,
        "contact_text": contact_text,
    }


def _build_assistant_preview(
    task: str, text: str, private_text: str, contact_text: str, match_id: str
) -> dict[str, Any]:
    task = "intro" if task == "intro" else "terms"
    if task == "intro":
        match = service.get_match_card(match_id) if match_id else None
        if match is None:
            raise ModelError("match_missing", "先选择一个已复核的配对")
        prepared = prepare_intro_input(_assistant_context(match), text)
        return {
            "task": "intro",
            "payload": prepared["payload"],
            "public_text": prepared["public_text"],
            "withheld": prepared["withheld"],
            "private_chars": len(private_text.strip()),
            "contact_chars": len(contact_text.strip()),
            "target_id": match_id,
        }
    prepared = prepare_terms_input(text, private_text, contact_text)
    return {
        "task": "terms",
        "payload": prepared["payload"],
        "public_text": prepared["public_text"],
        "withheld": prepared["withheld"],
        "private_chars": len(private_text.strip()),
        "contact_chars": len(contact_text.strip()),
        "target_id": "",
    }


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    data = service.dashboard()
    featured = next((row for row in data["matches"] if row["state"] == "reviewed"), None)
    if featured is None:
        featured = data["matches"][0] if data["matches"] else None
    return _page(
        request,
        "landing.html",
        {
            "data": data,
            "featured": featured,
            "counts": data["counts"],
        },
    )


@app.get("/app", response_class=HTMLResponse)
def workbench(request: Request, state: str = "all", scanned: int = 0):
    data = service.dashboard()
    matches = data["matches"]
    if state in ("proposed", "reviewed", "ready", "drafted", "declined", "withdrawn"):
        matches = [row for row in matches if row["state"] == state]
    return _page(
        request,
        "workbench.html",
        {
            "data": data,
            "matches": matches,
            "state": state,
            "scanned": scanned,
            "counts": data["counts"],
        },
    )


@app.post("/app/candidates/scan")
def scan_candidates():
    created = db.scan_candidates()
    return RedirectResponse(f"/app?scanned={created}", status_code=303)


@app.get("/app/members", response_class=HTMLResponse)
def member_list(request: Request, q: str = ""):
    members = service.member_cards()
    query = q.strip()
    if query:
        members = [
            row for row in members if query in row["name"] or query in row["role"] or query in row["organization"]
        ]
    return _page(request, "members.html", {"members": members, "q": q})


@app.get("/app/members/new", response_class=HTMLResponse)
def member_new(request: Request, draft: str = ""):
    values: dict[str, Any] = {"source_note": "成员自填", "offer_tags": [], "need_tags": []}
    draft_view = db.get_assistant_draft(draft) if draft else None
    if draft_view and draft_view["task"] == "terms":
        values.update(draft_view["fields"])
        values["offer_tags"] = draft_view["fields"].get("offer_tags", [])
        values["need_tags"] = draft_view["fields"].get("need_tags", [])
    return _page(
        request,
        "member_form.html",
        {
            "values": values,
            "mode": "new",
            "member": None,
            "topics": TOPIC_VOCAB,
            "draft": draft_view,
            "error": "",
        },
    )


@app.post("/app/members")
async def member_create(request: Request):
    values = await _member_values(request)
    try:
        member_id = db.create_member(values)
    except DomainError as exc:
        return _page(
            request,
            "member_form.html",
            {
                "values": values,
                "mode": "new",
                "member": None,
                "topics": TOPIC_VOCAB,
                "draft": None,
                "error": str(exc),
            },
            status_code=400,
        )
    return RedirectResponse(f"/app/members/{member_id}", status_code=303)


@app.get("/app/members/{member_id}", response_class=HTMLResponse)
def member_detail(request: Request, member_id: str):
    member = service.member_detail(member_id)
    if member is None:
        return _page(request, "404.html", {"message": "成员不存在"}, status_code=404)
    activities = [row for row in db.list_activity(80) if row["entity_id"] == member_id]
    return _page(request, "member_detail.html", {"member": member, "activities": activities})


@app.get("/app/members/{member_id}/edit", response_class=HTMLResponse)
def member_edit(request: Request, member_id: str, draft: str = ""):
    member = db.get_member(member_id)
    terms = db.get_terms(member_id)
    if member is None or terms is None:
        return _page(request, "404.html", {"message": "成员不存在"}, status_code=404)
    values = {**member, **terms, "base_revision": terms["revision"]}
    draft_view = db.get_assistant_draft(draft) if draft else None
    if draft_view and draft_view["task"] == "terms":
        values.update(draft_view["fields"])
        values["offer_tags"] = draft_view["fields"].get("offer_tags", [])
        values["need_tags"] = draft_view["fields"].get("need_tags", [])
    return _page(
        request,
        "member_form.html",
        {
            "values": values,
            "mode": "edit",
            "member": member,
            "topics": TOPIC_VOCAB,
            "draft": draft_view,
            "error": "",
        },
    )


@app.post("/app/members/{member_id}")
async def member_update(request: Request, member_id: str):
    form = await request.form()
    values = await _member_values(request)
    base_revision = _base_revision(str(form.get("base_revision", "")))
    try:
        db.update_member(member_id, values, base_revision)
    except RevisionConflict as exc:
        return _conflict(request, exc, f"/app/members/{member_id}/edit")
    except DomainError as exc:
        member = db.get_member(member_id)
        return _page(
            request,
            "member_form.html",
            {
                "values": values,
                "mode": "edit",
                "member": member,
                "topics": TOPIC_VOCAB,
                "draft": None,
                "error": str(exc),
            },
            status_code=400,
        )
    return RedirectResponse(f"/app/members/{member_id}", status_code=303)


@app.post("/app/members/{member_id}/withdraw")
async def member_withdraw(request: Request, member_id: str):
    form = await request.form()
    note = str(form.get("note", ""))
    terms = db.get_terms(member_id)
    if terms is None:
        return _page(request, "404.html", {"message": "成员不存在"}, status_code=404)
    try:
        db.withdraw_member(member_id, note, _base_revision(str(form.get("base_revision", ""))))
    except RevisionConflict as exc:
        return _conflict(request, exc, f"/app/members/{member_id}")
    except DomainError as exc:
        return _page(request, "400.html", {"message": str(exc), "back": f"/app/members/{member_id}"}, status_code=400)
    return RedirectResponse(f"/app/members/{member_id}", status_code=303)


@app.get("/app/matches", response_class=HTMLResponse)
def match_list(request: Request):
    return _page(request, "matches.html", {"matches": service.all_matches()})


@app.get("/app/matches/new", response_class=HTMLResponse)
def match_new(request: Request):
    return _page(request, "match_new.html", {"members": service.member_cards()})


@app.post("/app/matches")
async def match_create(request: Request):
    form = await request.form()
    a_id = str(form.get("member_a_id", ""))
    b_id = str(form.get("member_b_id", ""))
    request_id = str(form.get("request_id", "")).strip() or None
    try:
        match_id = db.create_match(a_id, b_id, request_id)
    except DomainError as exc:
        return _page(
            request,
            "match_new.html",
            {
                "members": service.member_cards(),
                "error": str(exc),
            },
            status_code=400,
        )
    return RedirectResponse(f"/app/matches/{match_id}", status_code=303)


@app.get("/app/matches/{match_id}", response_class=HTMLResponse)
def match_detail(request: Request, match_id: str):
    match = service.get_match_card(match_id)
    if match is None:
        return _page(request, "404.html", {"message": "配对不存在"}, status_code=404)
    drafts = db.list_drafts(match_id)
    events = db.list_consent_events(match_id)
    activities = [
        row
        for row in db.list_activity(120)
        if row["entity_id"] == match_id or row["entity_id"] in {d["id"] for d in drafts}
    ]
    return _page(
        request,
        "match_detail.html",
        {
            "match": match,
            "drafts": drafts,
            "events": events,
            "activities": activities,
        },
    )


def _review_page(
    request: Request,
    *,
    review: dict[str, Any] | None = None,
    match: dict[str, Any] | None = None,
    ai: dict[str, Any] | None = None,
    error: str = "",
    memo_body: str = "",
    conflict: dict[str, Any] | None = None,
    saved: bool = False,
    status_code: int = 200,
):
    return _page(
        request,
        "ai_review.html",
        {
            "ai": ai or settings_store.ai_view(),
            "review": review,
            "match": match,
            "error": error,
            "memo_body": memo_body,
            "conflict": conflict,
            "saved": saved,
            "destination": review_task.destination_label(settings_store.ai_config() or {}),
        },
        status_code=status_code,
    )


def _source_token(match: dict[str, Any]) -> str:
    return str(match.get("updated_at") or match.get("revision") or match.get("id") or "")


def _drive_task(state: dict[str, Any], match: dict[str, Any], config: dict[str, str]) -> dict[str, Any]:
    state = review_task.drive(state, match, build_model_client(config), config,
                              lambda st, expected: review_task.save_task(st, expected))
    expected = int(state["version"])
    state["version"] = expected + 1
    if state["status"] == "done" and not state.get("review_id"):
        state["result"]["review_id"] = f"review-{state['task_id']}"
        state["review_id"] = db.store.save_review(state["result"])
    review_task.save_task(state, expected)
    return state


def _load_review(review_id: str) -> dict[str, Any]:
    record = db.store.get_review(review_id)
    if record is None:
        raise NotFound("复核记录不存在")
    return record


@app.get("/app/matches/{match_id}/ai-review", response_class=HTMLResponse)
def review_consent(request: Request, match_id: str):
    match = service.get_match_card(match_id)
    if match is None:
        return _page(request, "404.html", {"message": "配对不存在"}, status_code=404)
    return _review_page(request, match=match)


@app.post("/app/matches/{match_id}/ai-review", response_class=HTMLResponse)
def review_run(request: Request, match_id: str, confirm: str = Form(""), config_fingerprint: str = Form("")):
    ai = settings_store.ai_view()
    match = service.get_match_card(match_id)
    if match is None:
        return _page(request, "404.html", {"message": "配对不存在"}, status_code=404)
    if confirm != "yes":
        return _review_page(
            request,
            match=match,
            ai=ai,
            error="请先核对发送范围并勾选确认，再发送给模型。",
        )
    config = settings_store.ai_config()
    if config is None or config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开确认页后再发送。", status_code=409)
    if config is None:
        return _review_page(
            request,
            match=match,
            ai=ai,
            error="尚未保存完整的 Base URL、模型名和 Key。",
        )
    token = _source_token(match)
    state = review_task.new_task(match, config, f"review:{match_id}:{token}", token)
    state, _created = review_task.create_task(state)
    if state["status"] == "done" and state.get("review_id"):
        return RedirectResponse(f"/app/reviews/{state['review_id']}", status_code=303)
    state = _drive_task(state, match, config)
    if state["status"] == "done" and state.get("review_id"):
        return RedirectResponse(f"/app/reviews/{state['review_id']}", status_code=303)
    return RedirectResponse(f"/app/review-tasks/{state['task_id']}", status_code=303)


@app.get("/app/review-tasks/{task_id}", response_class=HTMLResponse)
def review_task_page(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return _page(request, "404.html", {"message": "复核任务不存在"}, status_code=404)
    return TEMPLATES.TemplateResponse(request, "review_task.html", {
        "task": state, "match": service.get_match_card(str(state.get("run_id", ""))),
        "ai": settings_store.ai_view(), "error": "",
        "destination": state.get("destination", ""),
    })

@app.post("/app/review-tasks/{task_id}/advance")
def review_task_advance(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    match = service.get_match_card(str(state.get("run_id", "")))
    config = settings_store.ai_config()
    if match is None or config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] in ("done", "cancelled"):
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["source_version"] != _source_token(match):
        expected = int(state["version"])
        state["version"] = expected + 1
        state["status"] = "stale"
        state["last_error"] = "源配对在任务开始后发生变化；请重新发起复核"
        review_task.save_task(state, expected)
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if state["status"] in ("paused", "failed"):
        expected = int(state["version"])
        state["version"] = expected + 1
        state["status"] = "running"
        state["last_error"] = ""
        state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
        review_task.save_task(state, expected)
    state = _drive_task(state, match, config)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/cancel")
def review_task_cancel(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is not None:
        try:
            review_task.cancel_task(state, int(state["version"]))
        except review_task.TaskConflict:
            pass
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/resume")
def review_task_resume(request: Request, task_id: str):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if review_task.config_fingerprint(config) != state["config_fingerprint"]:
        return TEMPLATES.TemplateResponse(request, "review_task.html", {
            "task": state, "match": service.get_match_card(str(state.get("run_id", ""))),
            "ai": settings_store.ai_view(),
            "error": "模型目的地或模型名已改变；请确认新目的地后再继续。",
            "destination": state.get("destination", ""),
        }, status_code=409)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    review_task.save_task(state, expected)
    match = service.get_match_card(str(state.get("run_id", "")))
    if match is not None:
        state = _drive_task(state, match, config)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)

@app.post("/app/review-tasks/{task_id}/reconfirm")
def review_task_reconfirm(request: Request, task_id: str, config_fingerprint: str = Form("")):
    state = review_task.get_task(task_id)
    if state is None:
        return RedirectResponse("/app", status_code=303)
    config = settings_store.ai_config()
    if config is None:
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    state["config_fingerprint"] = review_task.config_fingerprint(config)
    state["destination"] = review_task.destination_label(config)
    state["model_label"] = config["model"]
    if state["status"] != "config_changed":
        return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)
    if config_fingerprint != review_task.config_fingerprint(config):
        return PlainTextResponse("确认页已过期；请重新打开任务页后再确认。", status_code=409)
    expected = int(state["version"])
    state["version"] = expected + 1
    state["status"] = "running"
    state["last_error"] = ""
    state["deadline_at"] = (datetime.now(timezone.utc) + review_task.TASK_TTL).isoformat()
    review_task.save_task(state, expected)
    return RedirectResponse(f"/app/review-tasks/{task_id}", status_code=303)


@app.get("/app/reviews/{review_id}.md")
def review_export_md(request: Request, review_id: str):
    try:
        record = _load_review(review_id)
    except NotFound:
        return _page(request, "404.html", {"message": "复核记录不存在"}, status_code=404)
    return PlainTextResponse(review_markdown(record), media_type="text/markdown; charset=utf-8")


@app.get("/app/reviews/{review_id}", response_class=HTMLResponse)
def review_result(request: Request, review_id: str, saved: int = 0):
    try:
        record = _load_review(review_id)
    except NotFound:
        return _page(request, "404.html", {"message": "复核记录不存在"}, status_code=404)
    return _review_page(request, review=record, saved=bool(saved))


@app.post("/app/reviews/{review_id}/memo", response_class=HTMLResponse)
async def review_save_memo(
    request: Request,
    review_id: str,
    memo_body: str = Form(""),
    revision: int = Form(0),
):
    try:
        record = _load_review(review_id)
    except NotFound:
        return _page(request, "404.html", {"message": "复核记录不存在"}, status_code=404)
    body = memo_body.strip()
    if not body:
        return _review_page(request, review=record, error="备忘录正文为空，未保存。", memo_body=body)
    try:
        db.store.update_review(review_id, revision, body, datetime.now(timezone.utc).isoformat())
    except RevisionConflict as exc:
        current = getattr(exc, "current", revision)
        fresh = db.store.get_review(review_id)
        return _review_page(
            request,
            review=fresh,
            error="复核备忘录已被其他会话保存，请核对后以当前版本为准。",
            memo_body=body,
            conflict={"current": current, "submitted": revision},
            status_code=409,
        )
    fresh = db.store.get_review(review_id)
    return _review_page(request, review=fresh, saved=True)


@app.post("/app/matches/{match_id}/review")
async def match_review(request: Request, match_id: str):
    form = await request.form()
    try:
        db.review_match(match_id, str(form.get("note", "")), _base_revision(str(form.get("base_revision", ""))))
    except RevisionConflict as exc:
        return _conflict(request, exc, f"/app/matches/{match_id}")
    except DomainError as exc:
        return _page(request, "400.html", {"message": str(exc), "back": f"/app/matches/{match_id}"}, status_code=400)
    return RedirectResponse(f"/app/matches/{match_id}", status_code=303)


@app.post("/app/matches/{match_id}/decline")
async def match_decline(request: Request, match_id: str):
    form = await request.form()
    try:
        db.decline_match(match_id, str(form.get("note", "")), _base_revision(str(form.get("base_revision", ""))))
    except RevisionConflict as exc:
        return _conflict(request, exc, f"/app/matches/{match_id}")
    except DomainError as exc:
        return _page(request, "400.html", {"message": str(exc), "back": f"/app/matches/{match_id}"}, status_code=400)
    return RedirectResponse(f"/app/matches/{match_id}", status_code=303)


@app.post("/app/matches/{match_id}/consent")
async def match_consent(request: Request, match_id: str):
    form = await request.form()
    try:
        db.record_consent(
            match_id,
            str(form.get("member_id", "")),
            str(form.get("status", "pending")),
            str(form.get("note", "")),
            _base_revision(str(form.get("base_revision", ""))),
        )
    except RevisionConflict as exc:
        return _conflict(request, exc, f"/app/matches/{match_id}")
    except DomainError as exc:
        return _page(request, "400.html", {"message": str(exc), "back": f"/app/matches/{match_id}"}, status_code=400)
    return RedirectResponse(f"/app/matches/{match_id}", status_code=303)


@app.post("/app/matches/{match_id}/draft")
async def match_draft(request: Request, match_id: str):
    form = await request.form()
    try:
        draft_id = db.create_draft(match_id, str(form.get("body_override", "")), str(form.get("subject_override", "")))
    except NotFound:
        return _page(request, "404.html", {"message": "配对不存在"}, status_code=404)
    except DomainError as exc:
        return _page(request, "400.html", {"message": str(exc), "back": f"/app/matches/{match_id}"}, status_code=400)
    return RedirectResponse(f"/app/drafts/{draft_id}", status_code=303)


@app.get("/app/drafts", response_class=HTMLResponse)
def draft_list(request: Request):
    drafts = []
    for row in db.list_drafts():
        view = service.draft_detail(row["id"])
        if view:
            drafts.append(view)
    return _page(request, "drafts.html", {"drafts": drafts})


@app.get("/app/drafts/{draft_id}.md", response_class=PlainTextResponse)
def draft_download(request: Request, draft_id: str):
    view = service.draft_detail(draft_id)
    if view is None:
        return PlainTextResponse("草稿不存在", status_code=404)
    return PlainTextResponse(
        view["full_text"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{draft_id}.md"'},
    )


@app.get("/app/drafts/{draft_id}", response_class=HTMLResponse)
def draft_detail(request: Request, draft_id: str):
    view = service.draft_detail(draft_id)
    if view is None:
        return _page(request, "404.html", {"message": "草稿不存在"}, status_code=404)
    return _page(request, "draft_detail.html", {"draft": view})


@app.post("/app/drafts/{draft_id}/revoke")
async def draft_revoke(request: Request, draft_id: str):
    form = await request.form()
    try:
        db.revoke_draft(draft_id, str(form.get("reason", "")))
    except NotFound:
        return _page(request, "404.html", {"message": "草稿不存在"}, status_code=404)
    except DomainError as exc:
        return _page(request, "400.html", {"message": str(exc), "back": f"/app/drafts/{draft_id}"}, status_code=400)
    return RedirectResponse(f"/app/drafts/{draft_id}", status_code=303)


@app.get("/app/exports", response_class=HTMLResponse)
def exports_page(request: Request):
    exports = service.build_exports()
    counts = db.summary_counts()
    sizes = {name: len(data) for name, data in exports["files"].items()}
    return _page(
        request,
        "exports.html",
        {
            "counts": counts,
            "exports": exports,
            "sizes": sizes,
            "pack_size": len(exports["pack"]),
        },
    )


@app.get("/app/exports/{name:path}")
def export_download(name: str):
    if name == "warm-intro-pack.zip":
        name = "pack"
    found = service.export_file(name)
    if found is None:
        return PlainTextResponse("导出文件不存在", status_code=404)
    data, filename = found
    media = (
        "application/zip"
        if filename.endswith(".zip")
        else ("application/json" if filename.endswith(".json") else "text/plain; charset=utf-8")
    )
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/app/assistant", response_class=HTMLResponse)
def assistant_page(request: Request):
    return _page(request, "assistant.html", _assistant_page_context("terms", "", "", ""))


@app.post("/app/assistant/preview")
def assistant_preview(
    request: Request,
    task: str = Form("terms"),
    text: str = Form(""),
    private_text: str = Form(""),
    contact_text: str = Form(""),
    member_id: str = Form(""),
    match_id: str = Form(""),
):
    context = _assistant_page_context(task, text, member_id, match_id, private_text, contact_text)
    try:
        preview = _build_assistant_preview(task, text, private_text, contact_text, match_id)
    except (ModelError, SettingsError) as exc:
        context["error"] = exc.message if isinstance(exc, ModelError) else str(exc)
        return _page(request, "assistant.html", context)
    context.update({"preview": preview, "text": preview["public_text"], "withheld": preview["withheld"]})
    return _page(request, "assistant.html", context)


@app.post("/app/assistant")
def assistant_run(
    request: Request,
    task: str = Form("terms"),
    text: str = Form(""),
    private_text: str = Form(""),
    contact_text: str = Form(""),
    member_id: str = Form(""),
    match_id: str = Form(""),
    confirm: str = Form(""),
):
    context = _assistant_page_context(task, text, member_id, match_id, private_text, contact_text)
    task = context["task"]
    ai = context["ai"]
    if not ai.get("configured"):
        context["error"] = "尚未保存完整的 Base URL、模型名和 Key；可以先手填，不会用本地规则假装模型成功。"
        return _page(request, "assistant.html", context)
    if confirm != "yes":
        try:
            preview = _build_assistant_preview(task, text, private_text, contact_text, match_id)
        except (ModelError, SettingsError) as exc:
            context["error"] = exc.message if isinstance(exc, ModelError) else str(exc)
            return _page(request, "assistant.html", context)
        context.update(
            {
                "preview": preview,
                "text": preview["public_text"],
                "withheld": preview["withheld"],
                "error": "请先查看发送预览并勾选确认；模型尚未收到请求。",
            }
        )
        return _page(request, "assistant.html", context)

    config = settings_store.ai_config()
    if config is None:
        context["error"] = "尚未保存完整的 Base URL、模型名和 Key；可以先手填，不会用本地规则假装模型成功。"
        return _page(request, "assistant.html", context)
    model_label = config["model"]
    try:
        if task == "intro":
            match = service.get_match_card(match_id) if match_id else None
            if match is None:
                raise ModelError("match_missing", "先选择一个已复核的配对")
            prepared = prepare_intro_input(_assistant_context(match), text)
            proposal = generate_intro_draft(prepared["context"], build_model_client(config), model_label)
            target_id = match_id
            saved_text = proposal["sent_text"]
        else:
            prepared = prepare_terms_input(text, private_text, contact_text)
            proposal = generate_terms_draft(prepared["public_text"], build_model_client(config), model_label)
            target_id = member_id
            saved_text = proposal["sent_text"]
        proposal["withheld"] = prepared["withheld"]
        draft_id = db.save_assistant_draft(task, target_id, saved_text, proposal["fields"], proposal, model_label)
        context.update(
            {
                "proposal": proposal,
                "draft_id": draft_id,
                "error": "",
                "text": prepared["public_text"],
                "withheld": proposal["withheld"],
            }
        )
    except SettingsError as exc:
        context["error"] = str(exc)
    except ModelError as exc:
        context["error"] = exc.message
    return _page(request, "assistant.html", context)


@app.post("/app/assistant/{draft_id}/apply")
def assistant_apply(request: Request, draft_id: str):
    row = db.get_assistant_draft(draft_id)
    if row is None:
        return _page(request, "404.html", {"message": "助手草稿不存在"}, status_code=404)
    if row["task"] == "terms":
        return RedirectResponse(f"/app/members/new?draft={draft_id}", status_code=303)
    if not row["target_id"]:
        return _page(
            request, "400.html", {"message": "助手草稿没有绑定配对", "back": "/app/assistant"}, status_code=400
        )
    try:
        actual_id = db.create_draft(
            row["target_id"], row["fields"].get("body", ""), row["fields"].get("subject", ""), row["model_label"]
        )
        db.mark_assistant_applied(draft_id)
    except DomainError as exc:
        return _page(
            request, "400.html", {"message": str(exc), "back": f"/app/matches/{row['target_id']}"}, status_code=400
        )
    return RedirectResponse(f"/app/drafts/{actual_id}", status_code=303)


@app.get("/app/me", response_class=HTMLResponse)
def me(request: Request):
    return _page(request, "me.html", {"settings": load_settings(), "drafts": db.list_drafts(limit=5)})


@app.get("/app/settings")
def settings_page(request: Request, saved: int = 0):
    return _page(
        request,
        "settings.html",
        {
            "settings": load_settings(),
            "ai": settings_store.ai_view(),
            "saved": bool(saved),
        },
    )


@app.post("/app/settings")
def save_profile(display_name: str = Form("本机管理员"), unit: str = Form("城南共创社")):
    settings_store.save_profile(display_name, unit)
    return RedirectResponse("/app/settings?saved=1", status_code=303)


@app.get("/app/settings/ai")
def ai_settings_page(request: Request, saved: int = 0):
    return _page(request, "settings_ai.html", {"ai": settings_store.ai_view(), "error": "", "saved": bool(saved)})


@app.post("/app/settings/ai")
def save_ai(base_url: str = Form(""), model: str = Form(""), api_key: str = Form("")):
    settings_store.save_ai(base_url, model, api_key)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/test")
def test_ai(request: Request):
    config = settings_store.ai_config()
    if config is None:
        return _page(
            request,
            "settings_ai.html",
            {"ai": settings_store.ai_view(), "error": "先保存 Base URL、模型名和 Key，再测试", "saved": False},
        )
    try:
        build_model_client(config).test_connection()
    except (ModelError, SettingsError) as exc:
        message = exc.message if isinstance(exc, ModelError) else str(exc)
        settings_store.mark_test(False, message)
        return _page(request, "settings_ai.html", {"ai": settings_store.ai_view(), "error": message, "saved": False})
    settings_store.mark_test(True)
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.post("/app/settings/ai/delete-key")
def delete_ai_key():
    settings_store.delete_key()
    return RedirectResponse("/app/settings/ai?saved=1", status_code=303)


@app.get("/legacy", response_class=HTMLResponse)
def legacy_page(request: Request):
    return _page(
        request,
        "legacy.html",
        {"fields": LEGACY_FIELDS, "sample": LEGACY_SAMPLE, "records": db.store.list("warm-intro", 10)},
    )


@app.post("/legacy/run")
async def legacy_run(request: Request):
    form = await request.form()
    fields = {str(item["name"]): str(form.get(str(item["name"]), "")) for item in LEGACY_FIELDS}
    try:
        data = execute(fields)
        db.store.save("warm-intro", data["status"], data["fields"], data["result"], data["id"])
    except LegacyDomainError as exc:
        return _page(
            request,
            "legacy.html",
            {
                "fields": LEGACY_FIELDS,
                "sample": LEGACY_SAMPLE,
                "records": db.store.list("warm-intro", 10),
                "values": fields,
                "error": str(exc),
            },
            status_code=400,
        )
    return RedirectResponse(f"/app/records/{data['id']}", status_code=303)


@app.post("/app/run")
async def legacy_run_alias(request: Request):
    return await legacy_run(request)


@app.get("/app/records", response_class=HTMLResponse)
def record_list(request: Request):
    return _page(request, "records.html", {"records": db.store.list("warm-intro", 40)})


@app.get("/app/records/{record_id}.md", response_class=PlainTextResponse)
def export_md(record_id: str):
    rec = db.store.get(record_id)
    if rec is None:
        return PlainTextResponse("记录不存在", status_code=404)
    return PlainTextResponse(
        _legacy_markdown(rec),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{record_id}.md"'},
    )


@app.get("/app/records/{record_id}.csv", response_class=PlainTextResponse)
def export_csv(record_id: str):
    rec = db.store.get(record_id)
    if rec is None:
        return PlainTextResponse("记录不存在", status_code=404)
    content = rec["result"].get("artifact", {}).get("content", "")
    if not content:
        rows = [{"label": m["label"], "value": m["value"]} for m in rec["result"].get("metrics", [])]
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=["label", "value"])
        writer.writeheader()
        writer.writerows(rows)
        content = out.getvalue()
    return PlainTextResponse(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{record_id}.csv"'},
    )


@app.get("/app/records/{record_id}", response_class=HTMLResponse)
def record_detail(request: Request, record_id: str):
    rec = db.store.get(record_id)
    if rec is None:
        return _page(request, "404.html", {"message": "记录不存在"}, status_code=404)
    return _page(request, "record.html", {"rec": rec})


def _legacy_markdown(rec: dict[str, Any]) -> str:
    lines = [f"# {rec['result']['title']}", "", rec["result"]["summary"], ""]
    for m in rec["result"].get("metrics", []):
        lines.append(f"- **{m['label']}**：{m['value']}")
    for section in rec["result"].get("sections", []):
        lines += ["", f"## {section['heading']}"]
        if section.get("type") == "table":
            lines.append("| " + " | ".join(section["columns"]) + " |")
            lines.append("| " + " | ".join("---" for _ in section["columns"]) + " |")
            for row in section["rows"]:
                lines.append("| " + " | ".join(str(v) for v in row) + " |")
        elif section.get("type") == "list":
            for item in section.get("items", []):
                lines.append(f"- {item}")
        else:
            lines.append(section.get("text", ""))
    return "\n".join(lines) + "\n"


@app.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return _page(request, "help.html", {"counts": db.summary_counts()})


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return _page(request, "404.html", {"message": "页面不存在"}, status_code=404)
    if exc.status_code == 409:
        return _page(request, "409.html", {"message": "页面版本已过期", "back": "/app"}, status_code=409)
    return _page(request, "400.html", {"message": "请求无法处理", "back": "/app"}, status_code=exc.status_code)


__all__ = ["app"]
