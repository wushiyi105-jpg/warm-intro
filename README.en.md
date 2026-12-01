# Warm Intro

**A local warm-introduction desk. Members write what they can offer and what they need; match reasons quote their own words; contact details are handed over only after both sides say yes.**

Warm Intro is built for one specific moment in an introduction: not an admin deciding for two people, but putting shared topics on the table, recording each side's consent separately, and only then handing over contact details. Contact details stay masked in the match queue, member pages and ordinary exports; full email addresses and phone numbers appear only on a valid draft and in `drafts/*.md`.

## What is in this build

The seeded database is a fictional South City co-creation group:

- **8 members**: 林岚 (brand designer), 周沐 (venue host), 陈禾 (product photographer), 许知 (brand writer), 唐宁 (illustrator), 顾言 (print adviser), 苏禾 (community operator), 方至 (localisation translator).
- **5 matches**:
  - `W-001` 林岚 × 周沐: brand design, venue; 林岚 said yes, 周沐 declined — `declined`, contacts hidden.
  - `W-002` 陈禾 × 许知: product photography, event coverage, brand writing; both said yes and `D-001` exists — `drafted`; the only sample with unlocked contacts.
  - `W-003` 唐宁 × 顾言: illustration, print, exhibition; 唐宁 said yes, 顾言 is pending — `reviewed`.
  - `W-004` 苏禾 × 方至: community operations; 方至 withdrew before a draft — `withdrawn`, no draft or contacts.
  - `W-005` 周沐 × 陈禾: venue; both pending — `proposed`, used to demonstrate review.
- **1 active draft** `D-001`: “陈禾 × 许知：产品摄影、活动跟拍”, with quotes from both members. Full contacts are appended only when rendering or exporting.
- Current counts: **8 members, 5 matches, 1 pending review, 1 pending consent, 0 ready, 1 drafted, 2 closed, 1 active draft, 1 match with unlocked contacts**.

The pages, `python -m warm_intro summary`, `examples/check.json` and `examples/warm-intro-pack.zip` all read the same database result.

## Run

```powershell
uv sync --locked
uv run python -m warm_intro seed --reset
uv run python -m warm_intro web --port 8000
```

Open `http://127.0.0.1:8000`.

- Database: `data/warm-intro.db`; override with `WARM_INTRO_DB`.
- Settings: `data/settings.json`; the model key is encrypted with Fernet on this machine.
- Health: `GET /health` returns version, members, matches, active drafts and unlocked count.
- An old database with only the `records` table is stamped `0001` before upgrading to `0002`; old records are kept.

Other commands:

```powershell
uv run python -m warm_intro summary
uv run python -m warm_intro doctor
uv run python -m warm_intro export --out examples
uv run python -m warm_intro demo
```

`seed --reset` clears the business tables and rebuilds the sample; use it only for local demos.

## One complete path

1. **Collect intent** `/app/members/new`: name, role, organisation, email/phone, what they offer, what they need, controlled topic tags and a source note. At least one contact method is required, but contact details never enter lists, queues or AI context.
2. **Workbench** `/app`: shared topics and the queue first. `proposed` means not reviewed; `reviewed` means reviewed but at least one side has not answered; only `ready` can produce a draft. Filter by state or scan new candidates.
3. **Review a match** `/app/matches/{id}`: both members' own words side by side, with a middle column saying who offers what and who needs what. Review moves it to consent; decline closes it.
4. **Record consent separately** `/app/matches/{id}/consent`: two independent forms for A/B, with pending, yes, no and withdrawn. Every change increments the match revision; a stale page gets a 409.
5. **Generate a draft** `/app/matches/{id}/draft`: allowed only when both sides said yes, terms are active and the match is not closed. The draft can be read, copied, downloaded as `.md` or printed.
6. **Revoke and revisit** `/app/drafts/{id}/revoke`: revoking a draft, declining or withdrawing closes the match, invalidates the draft and hides contact details. History remains readable.
7. **Export** `/app/exports`: individual CSV/Markdown files, `check.json`, `SHA256SUMS.txt` and a ZIP with fixed order/timestamps that repeats byte-for-byte in the same environment. `intro-queue.csv`, `members.csv` and `consents.csv` contain no full contact details.

## Real exports

`examples/` is generated from the current seeded database:

```text
examples/
  intro-queue.csv          5 matches, shared topics, consent states; no full contacts
  members.csv              8 members and topic tags; masked contacts only
  consents.csv             10 consent records; no contacts
  drafts/index.csv         draft index; D-001 contact_exposed=yes
  drafts/D-001.md          D-001 body plus both full contact blocks
  check.json               counts, state distribution, pending queues and privacy policy
  README.txt               file guide
  SHA256SUMS.txt
  warm-intro-pack.zip      archive with fixed order/timestamps; repeatable in the same environment
```

## Privacy and consent boundary

- `mask_email()` / `mask_phone()` keep only a recognisable shape. Member lists, member details, match queues, match details and the three CSV exports use masks only.
- `contact_block()` emits full contacts only when both sides consented, terms are active, the match was reviewed and the draft is active. The match page's `a_contact` / `b_contact` fields are always masked.
- A member detail page with an active draft still shows only masks and “已有双方同意的配对”.
- Before any model call, public text is sanitised locally: explicit private sections, mobile/landline numbers, email addresses, ID numbers, bank cards, WeChat IDs and QQ numbers stay on the machine and never enter `propose_fields()` user content. Email/phone-like strings in model output are still replaced by `redact_contacts()`. The model cannot write to the database, send messages or change permissions.
- After a decline, withdrawal or draft revocation, the draft body remains readable but the contact block is locked and the copied text no longer includes contacts.

## AI assistant

`/app/assistant` supports two tasks:

- `terms`: turn a member's own description into offers, needs and controlled topic tags; every field is marked pending review.
- `intro`: draft introduction wording from public topics and both members' own words; contact details are never sent.

The form separates public text, local-only notes and contact details. `POST /app/assistant/preview` shows the actual `TASK=...` user content and every locally withheld item; the model is called only after the user checks `confirm=yes`. Both `terms` and `intro` sanitise again immediately before sending. Drafts store only the sanitised public text, and the result page can expand the actual sent content. Saving `/app/settings` redirects 303 to `?saved=1` and shows “设置已保存.”; the notice disappears after a plain refresh while the values remain.

`/app/settings/ai` accepts an OpenAI-compatible `/chat/completions` endpoint. Saving stores configuration without calling the model; “Test connection” sends one minimal request. The key is encrypted with Fernet and only the last four characters are shown. Missing key, authentication failure, rate limiting, timeout, empty content and JSON protocol errors all have explicit states; the user can continue by hand. There is no local-rule fallback pretending to be AI. CI never calls a third-party model; real model verification needs your own key.

## Engineering

FastAPI + Jinja + SQLite + SQLAlchemy + Alembic + Pydantic + Typer, Python ≥3.10.

```text
warm_intro/domain/     shared topics, quotes, state machine, contact masks/unlock, draft text
warm_intro/app/        workbench, match/member cards, draft detail, exports, AI drafts
warm_intro/ports/      ModelClient and legacy store protocols
warm_intro/adapters/   SQLAlchemy models, SQLite, OpenAI-compatible client
warm_intro/iface/      FastAPI routes, product config, Fernet settings store
```

Local checks:

```powershell
uv run ruff check .
uv run mypy warm_intro
uv run pytest --cov=warm_intro --cov-report=term-missing
uv run alembic upgrade head
uv run python -m warm_intro doctor
```

CI runs on Python 3.10 and 3.12: locked sync, Ruff, mypy, pytest + coverage (≥70%), empty-database migration, real export checks and Docker health; tags build a GHCR image and publish Release assets. The legacy `/legacy`, `/legacy/run`, `/app/run` entries and the `records` table remain available.

## Known limits

- Local single-user build: no login, roles or signed audit trail. Add an identity and permission layer before multi-user deployment.
- Contact unlock is a business state, not encrypted storage; the SQLite file still needs operating-system permissions.
- Withdrawing all terms affects related matches; there is no email/SMS notification, only local state changes.
- Real model connectivity has not been verified with a developer key; real-user testing, weak networks, mobile keyboard behaviour and Safari/old Android still need field validation.
- Search is a local SQLite substring match over name, role and organisation; no pinyin, tokenisation or full-text search.

## UI evidence

Screenshots are real Playwright/Chromium captures from this build, not mockups. See `assets/shots/`, `assets/shots-metrics.json` and `assets/demo.gif`.

- 26 captures cover landing, workbench, member list/new/detail, match list/review/consent/drafted, draft, exports, assistant (including send preview), model settings, settings save/refresh, 768/390 layouts, 404 and a real 409.
- At 1280 / 768 / 390 the page `scrollWidth` equals `innerWidth`; there is no horizontal page overflow.
- The real 409 comes from two browser contexts opening the same member edit page: the first save increments the revision, the second submits an old `base_revision` and is refused.
- A real browser form path was exercised with Playwright: create a member (including checkbox topics) → review `W-005` → record both consents → generate draft `D-002` → return to the workbench and confirm contacts are still masked.

## Author

大钊 · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 17382987315

## License

MIT.
