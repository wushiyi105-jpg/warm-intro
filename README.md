# Warm Intro

**引荐台。成员填想找什么、能提供什么；配对理由只引用双方原话，双方都同意后才把联系方式放进一份可复制草稿。**

Warm Intro 只处理引荐里最关键的一刻：不是管理员替两个人决定，而是把共同议题摆上桌，分别记录双方意愿，等两边都点头，再把联系方式递过去。联系方式在配对队列、成员页和普通导出里始终是掩码；完整邮箱和电话只出现在有效草稿页与 `drafts/*.md`。

## 这次交付的真实样例

当前种子库是一份虚构的城南共创社成员名册，不是截图倒推：

- **8 位成员**：林岚（品牌设计师）、周沐（活动空间主理人）、陈禾（产品摄影师）、许知（品牌文案）、唐宁（插画师）、顾言（印刷顾问）、苏禾（社群运营）、方至（本地化翻译）。
- **5 对配对**：
  - `W-001` 林岚 × 周沐：共同议题品牌设计、活动场地；林岚同意、周沐拒绝，状态 `declined`，联系方式隐藏。
  - `W-002` 陈禾 × 许知：共同议题产品摄影、活动跟拍、品牌文案；双方同意，已有 `D-001`，状态 `drafted`，这是唯一解锁联系方式的样例。
  - `W-003` 唐宁 × 顾言：共同议题插画、印刷、展陈；唐宁同意、顾言待回应，状态 `reviewed`。
  - `W-004` 苏禾 × 方至：共同议题社群运营；方至在草稿生成前撤回，状态 `withdrawn`，无草稿、无联系方式。
  - `W-005` 周沐 × 陈禾：共同议题活动场地；双方待回应，状态 `proposed`，用于演示复核。
- **1 份有效草稿** `D-001`：主题「陈禾 × 许知：产品摄影、活动跟拍」，正文引用双方原话，完整联系方式只在渲染/导出时追加。
- 当前计数：**成员 8、配对 5、待复核 1、待征询 1、可起草 0、已起草 1、已关闭 2、有效草稿 1、可解锁联系方式的配对 1**。

页面、`python -m warm_intro summary`、`examples/check.json` 和 `examples/warm-intro-pack.zip` 使用同一份数据库结果，不是手写展示文案。

## 跑起来

```powershell
uv sync --locked --default-index https://pypi.org/simple
uv run python -m warm_intro seed --reset
uv run python -m warm_intro web --port 8000
```

打开 `http://127.0.0.1:8000`。

- 数据库默认 `data/warm-intro.db`，环境变量 `WARM_INTRO_DB` 可覆盖。
- 模型设置默认 `data/settings.json`，Key 使用 Fernet 密文本机保存。
- 健康检查：`GET /health` 返回版本、成员、配对、有效草稿和解锁数。
- 旧库只有 `records` 表时，`init_db()` 会先 `stamp 0001` 再升级到 `0002`，旧记录保留。

其他命令：

```powershell
uv run python -m warm_intro summary
uv run python -m warm_intro doctor
uv run python -m warm_intro export --out examples
uv run python -m warm_intro demo
uv run python -m warm_intro seed --reset
```

`seed --reset` 会清空业务表并重建样例，只用于本地演示；不要对真实名册执行。

## 一条完整路径

1. **收成员意向** `/app/members/new`：姓名、角色、组织、邮箱/电话、能提供什么、想找什么、受控议题标签和来源备注。邮箱和电话至少留一个，但不进入列表、队列或 AI 上下文。
2. **工作台** `/app`：先看共同议题和待处理队列；`proposed` 是未复核，`reviewed` 是已复核但至少一方待回应，`ready` 才可起草。可以按状态筛选，也可以扫描新候选。
3. **复核配对** `/app/matches/{id}`：左右并排看双方原话，中间逐条列出「谁提供什么、谁需要什么」；确认后才进入意愿征询，拒绝则关闭。
4. **分别记录意愿** `/app/matches/{id}/consent`：A/B 两个独立表单，状态为待回应、同意、拒绝、撤回；每次记录递增配对版本，旧页面提交返回 409。
5. **生成草稿** `/app/matches/{id}/draft`：只有双方都同意、条款仍有效、配对未关闭时才允许；生成后在 `/app/drafts/{id}` 阅读、复制全文、下载 `.md` 或打印。
6. **撤回与回访** `/app/drafts/{id}/revoke`：撤回草稿或任一方改为拒绝/撤回后，配对关闭、草稿失效、联系方式不再显示；成员页和配对页仍可回看历史。
7. **导出** `/app/exports`：下载逐文件 CSV/Markdown、`check.json`、`SHA256SUMS.txt` 和固定顺序/时间戳、同环境可重复的 ZIP；`intro-queue.csv`、`members.csv`、`consents.csv` 不含完整联系方式。

## 真实产物

`examples/` 由当前种子库真实导出：

```text
examples/
  intro-queue.csv          5 对配对、共同议题、双方意愿和状态；无完整联系方式
  members.csv              8 位成员和意向标签；联系方式仅掩码
  consents.csv             10 条意愿记录；无联系方式
  drafts/index.csv         草稿清单；D-001 contact_exposed=yes
  drafts/D-001.md          D-001 正文 + 双方完整联系方式
  check.json               计数、状态分布、待复核/待征询和隐私边界
  README.txt               文件说明
  SHA256SUMS.txt
  warm-intro-pack.zip      固定文件顺序与时间戳、同环境可重复的归档
```

`check.json` 的 `contact_policy` 原文是：只有双方同意且草稿有效的引荐稿包含联系方式；队列、成员和同意导出只含掩码。

## 隐私与授权边界

- `mask_email()` / `mask_phone()` 只保留可识别格式，不泄露完整值。成员列表、成员详情、配对队列、配对详情和 `intro-queue.csv`、`members.csv`、`consents.csv` 都只使用掩码。
- 完整邮箱和电话只由 `contact_block()` 在「双方同意 + 条款有效 + 配对已复核 + 草稿有效」时生成，进入草稿详情和 `drafts/*.md`；配对页的 `a_contact` / `b_contact` 永远是掩码。
- 成员详情即使存在有效草稿也只显示掩码和「已有双方同意的配对」，不直接展示联系方式。
- AI 请求前先在本机清洗公开文本：显式私有段、手机号、座机、邮箱、证件号、银行卡号、微信号和 QQ 号只留在本机，不进入 `propose_fields()` 的 user content；模型输出中的邮箱/电话仍会被 `redact_contacts()` 替换为占位文本。模型不能直接改数据库、发消息或改变授权。
- 拒绝、撤回、草稿撤回后，草稿页面仍可回看正文，但联系方式块显示「未解锁」，复制全文不再包含联系方式。

## AI 助手

`/app/assistant` 支持两个任务：

- `terms`：从成员自述整理能提供、想找和受控议题标签，所有字段标记「待确认」。
- `intro`：根据配对公开议题和双方原话起草引荐措辞，不接收联系方式。

表单拆成公开文本、仅本机备注、联系方式三栏。`POST /app/assistant/preview` 先展示实际 `TASK=...` user content 和本机保留项，用户勾选 `confirm=yes` 后才调用模型；`terms` 与 `intro` 的请求都会在发出前再次清洗。草稿只保存清洗后的公开文本，页面可展开查看实际发送内容。设置页保存后 303 到 `?saved=1` 并显示「设置已保存。」，刷新后提示消失、值保留。

模型接入在 `/app/settings/ai`：OpenAI 兼容 `/chat/completions`，保存只保存配置，不请求模型；「测试连接」才发一次最小请求。Key 使用 Fernet 密文本机保存，页面只显示末四位。未配置、鉴权失败、限流、超时、空内容或 JSON 协议错误都有明确状态，用户可手填继续；不会用本地规则假装 AI 成功。CI 不调用第三方模型，真实模型连接需要你用自己的 Key 主动验证。

## 工程

FastAPI + Jinja + SQLite + SQLAlchemy + Alembic + Pydantic + Typer，Python ≥3.10。

```text
warm_intro/domain/     共同议题、原话引用、状态机、联系方式掩码/解锁、草稿正文
warm_intro/app/        工作台、配对卡、成员卡、草稿详情、导出、AI 草稿
warm_intro/ports/      ModelClient 和旧存储协议
warm_intro/adapters/   SQLAlchemy 模型、SQLite、OpenAI 兼容客户端
warm_intro/iface/      FastAPI 路由、产品配置、Fernet 设置存储
```

本地检查：

```powershell
uv run ruff check .
uv run mypy warm_intro
uv run pip-audit
uv run pytest --cov=warm_intro --cov-report=term-missing
uv run alembic upgrade head
uv run python -m warm_intro doctor
```

CI 在 Python 3.10 / 3.12 上跑锁依赖、Ruff、mypy、pytest + coverage（≥70%）、空库迁移、真实导出检查、Docker health；tag 时构建 GHCR 镜像并发布 Release 资产。旧版 `/legacy`、`/legacy/run`、`/app/run` 和 `records` 表继续保留，已有 CSV/Markdown 记录可打开和下载。

## 已知边界

- 本地单机版，无多用户登录、角色权限或签名审计；多人部署前必须补身份与权限层。
- 联系方式解锁是业务状态，不是加密存储；数据库文件本身仍需操作系统权限保护。
- 成员撤回全部条款会影响相关配对；当前不做邮件/短信通知，只在本机记录状态。
- 真实模型连接未由开发者 Key 代验；真实用户试用、弱网、手机键盘展开和 Safari/旧安卓仍需实测。
- 搜索是本地 SQLite 的姓名/角色/组织模糊匹配，不做拼音、分词或全文检索。

## 界面证据

以下为本机实跑、Playwright + Chromium 无头截图的真实页面，不是效果图：

![引荐工作台 1280](assets/shots/02-workbench-1280.png)

![配对复核 1280](assets/shots/07-match-review-1280.png)

![已生成草稿 1280](assets/shots/10-draft-1280.png)

- 26 张截图覆盖落地页、工作台、成员列表/登记/详情、配对列表/复核/征询/已起草、草稿、导出、AI 助手（含发送预览）、模型设置、设置保存/刷新、768/390 手机布局、404 与真实 409。
- 1280 / 768 / 390 的 `scrollWidth` 均等于 `innerWidth`，页面无横向溢出；指标见 `assets/shots-metrics.json`。
- 真实 409 由两个浏览器上下文先后打开同一成员编辑页触发：第一个保存后版本递增，第二个用旧 `base_revision` 提交，返回 409 且不覆盖。
- 真实浏览器表单路径已用 Playwright 跑通：登记成员（含 checkbox 议题）→ 复核 `W-005` → 分别同意 → 生成 `D-002` → 回工作台确认联系方式仍为掩码。
- `assets/demo.gif` 是工作台到草稿的短流程录屏；源视频不入库，只提交压缩 GIF。

## 作者

大钊 · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 17382987315

## 许可

MIT。
