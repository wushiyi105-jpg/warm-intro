# 变更记录

## 0.1.16 · 2026-12-04

- D2：`claim_attempt` 增加显式执行者 owner，执行者身份只来自本次执行令牌，不再从数据库快照的 `lease_owner` 继承；活跃租约下第二执行者直接冲突，过期才可接管。
- 执行者令牌不写入持久化 payload；paused/cancelled 清租约；`save_task` 用同一令牌做运行态回写门禁；`drive` 不再用进程内锁串行化租约判定。
- 新增 `tests/test_lease_owner.py`：A 持租约时 B 重载后零推进、到期接管与旧 owner 回写拒绝、失败/取消释放、attempts 预算。远端 CI 结果见本 tag JUnit。

## 0.1.6 · 2026-12-03

- R3 并发补证：两条独立 SQLite 连接以同一 revision 同时保存复核备忘录，只一条成功，另一条返回可恢复冲突；数据库保留成功内容。仅测试与证据变更，业务代码不变。
- 版本 0.1.6。

# 变更记录

## 0.1.15 · 2026-12-03

- 修复 mypy：页脚版本改用已归一化的 `SLUG` 读取分发包版本，避免 `PRODUCT["name"]` 的 `object` 类型调用 `.lower()`。
- 不改变 D1–D5 行为与页面口径。
- 版本 0.1.15。

## 0.1.14 · 2026-12-03

- 重新生成 `uv.lock`：全部包源固定到 pypi.org，避免本机 `uv run` 把锁文件写回镜像源。
- 不改变 D1–D5 行为与页面口径。
- 版本 0.1.14。

## 0.1.13 · 2026-12-03

- 修复 tag CI：`uv.lock` 的包源统一到 pypi.org，`uv sync --locked` 不再因本地镜像源缺失失败。
- 修复 `ruff format --check` 未通过文件；不改变 D1–D5 行为与页面口径。
- 版本 0.1.13。

## 0.1.12 · 2026-12-03

- D1 任务页暂停/失败表单改为提交 `/resume`，advance 在暂停态先做恢复状态转换，按钮不再静默无效。
- D2 模型调用前抢占改为带 owner 的租约 CAS：未到期租约拒绝第二个执行者，过期租约才可接管；只有持有者能续租或写运行态结果。
- D3 `/reconfirm` 绑定页面配置指纹并展示旧/新目的地与模型；页面打开后配置再变返回 409，不再自动采用最新配置。
- D4 复核结果 ID 改为由 task_id 决定的稳定值，column-map 完成态补写引用且保存幂等。
- D5 任务页截图改为同提交 uvicorn 真实路由 + SQLite 持久化任务 + Playwright 实际访问，记录 URL、任务 ID 与动作状态。
- 版本 0.1.12。## 0.1.11 · 2026-12-03

- C1 重放检查点新增工具名、规范化参数和源版本绑定；复用前逐项比对，参数不一致直接拒绝，避免跨任务或改参后误用旧结果。
- C10 完成态与固定结果 ID 按同一顺序落库；config-map 增加“结果已写、引用未写”恢复路径，任务页可补引用且不重跑模型；取消任务不再被复核入口自动改回运行。
- 回归覆盖重放元数据、暂停后真实 `/resume` 端点和完成态补引用；版本 0.1.11。

## 0.1.10 · 2026-12-03

- C1 重放检查点新增工具名、规范化参数和源版本绑定；复用前逐项比对，参数不一致直接拒绝，避免跨任务或改参后误用旧结果。
- C10 完成态与固定结果 ID 按同一顺序落库；config-map 增加“结果已写、引用未写”恢复路径，任务页可补引用且不重跑模型；取消任务不再被复核入口自动改回运行。
- 回归覆盖重放元数据、暂停后真实 `/resume` 端点和完成态补引用；版本 0.1.10。

## 0.1.9 · 2026-12-03

- 修正 `uv.lock` 中写死的阿里云索引为 PyPI，匹配 CI 的 `UV_DEFAULT_INDEX`；业务行为不变。
- 版本 0.1.9。

## 0.1.8 · 2026-12-03

- 修复 v0.1.7 的 CI 阻塞：测试格式、mypy rowcount 类型、锁文件索引与 pypi 不一致；业务行为不变。
- 版本 0.1.8。

## 0.1.7 · 2026-12-03

- 按 Codex C1–C10 复验整改：工具执行改为显式注入，避免并发任务串线；模型调用前在数据库抢占执行权并预留 attempt，失败调用也计入 8 次预算；恢复、取消、配置指纹和确认页过期校验补齐。
- 复核完成时先落结果再写完成态，任务 ID 派生固定结果 ID，重复恢复不会重复生成复核单；任务页恢复真实产品用语和返回路由，补 1280/768/390/360 截图。
- 版本 0.1.7。

## 0.1.5 · 2026-12-03

- 按 R2 增加可恢复的 AI 复核任务：每次模型/工具调用成功即写 `records`（kind=`intro-task`）检查点；进程退出或请求中断后从第一个未完成调用继续，已完成的工具步骤不重复执行。
- 任务支持暂停恢复、取消、幂等键（配对 id + 配对更新时间）、并发 `version` 条件写、8 次模型调用/15 分钟预算；配对变化停在 `stale`，目的地/模型/Key 指纹变化停在 `config_changed`。
- 按 R3 把 `update_review` 改为带 revision 条件的原子 UPDATE，并发保存只允许一个写入者成功，冲突方拿到最新 revision。
- 按 R4 把复核 POST 从 `async def` 改为同步处理器，模型 HTTP 请求交给线程池执行，不再阻塞事件循环。
- 按 R5 新增「同一决策器因 observation 改变下一步」的行为测试；按 R7 规划轨迹严格限制在 5 步内。
- 按 R8 在确认页和任务页显示本次请求目的地主机与模型名。
- 版本 `0.1.4 → 0.1.5`。

## 0.1.4 · 2026-12-02

- 新增 AI 引荐配对复核台：`app/ai_review.py` 组装公开上下文、四个受限工具（`match_context` / `pending_consents` / `member_context` / `intro_basis`）、引用解析、判断/解释/备忘录校验与最多 5 步规划收口。
- 模型端口与 OpenAI 兼容适配器补齐 `plan_trace` / `judge_trace` / `explain_trace` / `generate_memo`；复核草稿复用旧 `records` 表（kind=`intro-review`），不新增数据库迁移。
- 判断风险下限由领域规则强制：一方拒绝/撤回或配对关闭 ≥ high，有待回应一方 ≥ medium，双方同意可出稿才可 none/low；引用只接受 `summary` / `metric:` / `member:` / `consent:` / `tool:`，解析不到的来源丢弃并标注。
- 备忘录可编辑、可保存、可导出 Markdown；保存走 `revision` 乐观锁，旧页面提交返回 409，保留本次输入并回填当前 revision。
- 新增四条复核提示词、复核页模板与样式、`tests/test_ai_review.py`、本地测试桩与证据采集脚本；配对详情页加入「AI 配对复核」入口。
- 版本号 `0.1.3` → `0.1.4`，CI health/export 断言同步，`uv.lock` 项目版本更新；dev 组补 `playwright`。
- 已知边界：真实模型 Key 未代验、真实用户试用 0、手机键盘/弱网/Safari/旧安卓未真机实测、Docker 只在 CI。

## 0.1.3 · 2026-12-01

- 修复 terms/intro 的原始自由文本外发边界：`prepare_terms_input()` / `prepare_intro_input()` 在调用模型前清洗公开文本，显式私有段、手机号、座机、邮箱、证件号、银行卡号、微信号和 QQ 号只留在本机。
- AI 助手改为「先预览、再确认」：表单拆成公开文本、仅本机备注、联系方式三栏；`POST /app/assistant/preview` 展示实际 `TASK=...` user content 和本机保留项，勾选 `confirm=yes` 后才调用模型。
- `generate_terms_draft()` / `generate_intro_draft()` 返回 `sent_text` 与 `withheld`；草稿只保存清洗后的公开文本，页面可展开查看实际发送内容。
- 设置页 `POST /app/settings` 改为 303 到 `?saved=1`，页面显示“设置已保存。”；去掉查询参数刷新后提示消失、值保留。
- 新增 `docs/AI-INPUT-EVIDENCE.json`、`docs/SETTINGS-SAVE-EVIDENCE.json` 和 4 张截图；截图总数 22 → 26。
- 版本号 `0.1.2` → `0.1.3`，CI health/export 断言同步，`uv.lock` 项目版本更新。
- 已知边界：真实用户 0、真实模型 Key 未代验、手机键盘/弱网/Safari/旧安卓未真机实测、Docker 只在 CI。

## 0.1.2 · 2026-12-01

- 从 v0.1.1 的「CSV 成员/同意匹配器」重做为完整引荐工作台：成员意向 → 共同议题 → 配对复核 → 双方分别同意 → 联系方式解锁 → 可复制引荐稿 → 导出。
- 新增 `M-001`…`M-008` 成员、`W-001`…`W-005` 配对、`D-001` 有效草稿和 10 条意愿记录；`W-002` 是唯一双方同意且有有效草稿的样例。
- 新增 `members`、`member_terms`、`introduction_requests`、`matches`、`consents`、`consent_events`、`intro_drafts`、`activity_log`、`assistant_drafts` 九张业务表；旧 `records` 表保留。
- 新增共同议题、原话引用、状态机、联系方式掩码/解锁和草稿正文；配对理由只引用双方原话，不接受模型自造标签。
- 联系方式只由 `contact_block()` 在双方同意且草稿有效时进入草稿页与 `drafts/*.md`；成员列表/详情、配对队列/详情和普通 CSV 只显示掩码。修复最初 `match_card` 把完整联系方式放进工作台卡片的泄漏。
- 扩展 AI 助手为 `terms` / `intro` 双任务；模型不接收联系方式，模型输出中的邮箱/电话会被正则替换。
- 新增 `/health`，返回版本、成员、配对、有效草稿和解锁数。
- 新增真实导出 `examples/`：`intro-queue.csv`、`members.csv`、`consents.csv`、`drafts/index.csv`、`drafts/D-001.md`、`check.json`、`README.txt`、`SHA256SUMS.txt` 和固定顺序/时间戳、同环境可重复的 `warm-intro-pack.zip`。
- 新增 Dockerfile、Docker health、Python 3.10/3.12 CI、mypy、coverage 门槛、空库迁移、导出断言、GHCR 和 Release 流程。
- 依赖升级到 `cryptography 50.0.2` / `pytest 9.2.0`，`pip-audit` 无已知漏洞；CI 增加依赖审计。
- 新增 22 张同构建 Playwright/Chromium 截图、`assets/shots-metrics.json` 和 `assets/demo.gif`；真实浏览器表单路径覆盖成员登记、W-005 复核、双方同意、D-002 生成与工作台掩码。
- 修复旧记录详情页 Jinja `section.items` 与字典方法冲突导致的 500；旧 `records` 记录仍可打开和下载。
- 已知边界：真实模型连接未由开发者 Key 代验；真实用户试用、弱网、手机键盘和 Safari/旧安卓仍需实测。

## 0.1.1 · 2026-11-29

- 新增独立模型设置页 `/app/settings/ai`：OpenAI 兼容 Base URL、模型名、Key；Key 以 Fernet 密文本机保存，页面只显示末四位。
- 保存配置不请求模型；测试连接才发一次最小请求，失败码进页面。
- AI 助手改为真实模型适配器：只提出字段候选，每条标「待确认」；无模型/超时/JSON 错误保留原文，不再用本地规则假装 AI。
- 工作台顶部显示最近处理摘要，并加入「让 AI 帮我填」入口。
- CI 使用 `set -o pipefail`，pytest 失败码不被 `tee` 吞掉；同提交 JUnit 写入 job summary 和公开日志。
- 边界：真实模型连接与真实用户试用仍需你用自己的 Key/真实任务验证；不以开发者 Key 代验。

## 0.1.0 · 2026-11-28

- 首个可运行版本：引荐台主流程、Web 工作台、CLI、SQLite 持久化与导出。
- 样例：1 对可起草。
