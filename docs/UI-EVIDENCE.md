# UI 证据

本仓 26 张真实浏览器截图，均由 Playwright 驱动 Chromium，按 CSS 视口截取。21 张为 0.1.2 起未改页面的基线；5 张为 v0.1.3 同提交截图：重拍 AI 助手页（`12`）+ 设置保存/刷新（`20`–`22`）+ AI 发送预览（`23`）。指标见 `assets/shots-metrics.json`。

| 文件 | 视口 | 页面 | 状态 |
| --- | --- | --- | --- |
| `assets/shots/01-landing-1280.png` | 1280×900 | 落地页 | 200 |
| `assets/shots/02-workbench-1280.png` | 1280×900 | 引荐工作台 | 200 |
| `assets/shots/03-members-1280.png` | 1280×900 | 成员列表（陈禾/许知仅标“有有效引荐稿”，仍显示掩码） | 200 |
| `assets/shots/04-member-new-1280.png` | 1280×900 | 登记成员 | 200 |
| `assets/shots/05-member-detail-1280.png` | 1280×900 | 成员详情（林岚，掩码） | 200 |
| `assets/shots/05b-member-drafted-1280.png` | 1280×900 | 有有效草稿的陈禾详情，仍是掩码 | 200 |
| `assets/shots/06-matches-1280.png` | 1280×900 | 配对列表 | 200 |
| `assets/shots/07-match-review-1280.png` | 1280×900 | W-005 复核前 | 200 |
| `assets/shots/08-match-consent-1280.png` | 1280×900 | W-003 双方意愿 | 200 |
| `assets/shots/09-match-drafted-1280.png` | 1280×900 | W-002 已起草，联系方式仍掩码 | 200 |
| `assets/shots/10-draft-1280.png` | 1280×900 | D-001 草稿正文 | 200 |
| `assets/shots/10b-draft-contact-1280.png` | 1280×900 | D-001 联系方式块（唯一完整显示处） | 200 |
| `assets/shots/11-exports-1280.png` | 1280×900 | 导出与隐私检查 | 200 |
| `assets/shots/12-assistant-1280.png` | 1280×900 | AI 助手（v0.1.3：公开文本、仅本机备注、联系方式三栏） | 200 |
| `assets/shots/13-settings-ai-1280.png` | 1280×900 | 模型设置 | 200 |
| `assets/shots/14-workbench-768.png` | 768×900 | 平板工作台 | 200 |
| `assets/shots/15-workbench-390.png` | 390×900 | 手机工作台 | 200 |
| `assets/shots/16-match-consent-390.png` | 390×900 | 手机意愿页，联系方式掩码分行 | 200 |
| `assets/shots/17-draft-390.png` | 390×900 | 手机草稿页 | 200 |
| `assets/shots/17b-draft-contact-390.png` | 390×900 | 手机草稿联系方式块 | 200 |
| `assets/shots/18-not-found-390.png` | 390×900 | 404 | 404 |
| `assets/shots/19-conflict-409-1280.png` | 1280×900 | 真实 409 冲突 | 409 |
| `assets/shots/20-settings-saved-1280.png` | 1280×900 | v0.1.3 设置保存成功，显示「设置已保存。」 | 200 |
| `assets/shots/21-settings-saved-390.png` | 390×900 | v0.1.3 手机设置保存成功 | 200 |
| `assets/shots/22-settings-refreshed-390.png` | 390×900 | v0.1.3 手机去掉 `saved=1` 刷新：提示消失、值保留 | 200 |
| `assets/shots/23-assistant-preview-1280.png` | 1280×900 | v0.1.3 AI 发送预览：公开文本已隐去手机号/邮箱/私有段 | 200 |

## 已核对的交互

- 1280 / 768 / 390 截图的 `scrollWidth` 均等于 `innerWidth`，页面无横向溢出；完整指标见 `assets/shots-metrics.json`。
- 成员列表、成员详情、W-002 配对详情和导出页都没有完整邮箱/电话；完整联系方式只出现在 D-001 草稿页和 `drafts/D-001.md`。
- 陈禾（M-003）虽有有效草稿，成员详情仍显示 `c***@example.com · 138****1003`，并只标“已有双方同意的配对”，不直接展示完整值。
- 真实 409 由两个浏览器上下文先后打开 M-001 编辑页触发：第一个页面保存后 revision 从 1 变 2，第二个页面用旧 `base_revision=1` 提交，返回 409 且不覆盖。
- 真实浏览器表单路径已跑通：`/app/members/new` 填表（活动策划/场地布置 checkbox）→ M-009 → W-005 复核 → 双方同意 → D-002 → 回工作台确认联系方式仍为掩码。
- 导出页的文件字节数与 SHA-256 前缀来自实际 `examples/`，不是静态文案。
- v0.1.3 设置页真实 POST 返回 303 到 `/app/settings?saved=1`；手机 390 截图显示「设置已保存。」，去掉查询参数刷新后提示消失、`引荐台值班` / `城西共创社` 仍保留。
- v0.1.3 AI 发送预览展示实际 `TASK=terms` user content：手机号/邮箱/私有段已在本机替换/移除，页面列出「已在本机隐去」项；截图时未勾选确认、未请求模型。

## 录屏

`assets/demo.gif` 为 560×350 的 Playwright 主流程录屏：落地页 → 工作台 → W-003 意愿 → 双方同意 → 生成草稿 → 回工作台。源视频不入库，只提交压缩后的 GIF。

## 未覆盖

- 真实用户试用、真实模型连接、弱网、手机键盘展开仍需实测。
- 截图只证明本机当前构建的页面状态；不替代多人部署的权限测试。
- 旧版 `/legacy` 页面未纳入本轮截图，兼容性由 HTTP 测试和 CI 的旧库升级覆盖。
- 本机没有 Docker；容器健康检查只在 CI 的 Ubuntu 环境执行。

## 真实路由截图（D5）

- 截图不是离线模板渲染：同提交启动 uvicorn，SQLite 中创建真实暂停任务，Playwright 访问 `/app/review-tasks/{task_id}`。
- 宽度：1280 / 768 / 390 / 360；证据 JSON 同时记录取消 POST、恢复 POST 与完成态页面检查。
