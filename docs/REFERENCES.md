# 参考记录

本仓从 `wushiyi105-jpg` 的空仓起步，没有 fork、没有导入上游历史、没有复制第三方整套代码或界面。以下只记录实际查阅的公开资料与借鉴点；没有读到的部分不写成已核对。

## 1. FastAPI 官方全栈项目 · 工程结构

- 仓库：https://github.com/fastapi/full-stack-fastapi-template
- 许可：MIT。
- 查阅时间：2026-12-01；阅读公开目录中的 `backend/app/api/`、`backend/app/tests/` 和 `.github/workflows/` 组织方式。
- 借鉴：路由只装配输入，用例承接业务，测试使用临时 SQLite；CI 锁依赖后跑检查。
- 本仓实现：`domain/app/ports/adapters/iface` 分层；`tests/conftest.py` 用临时数据库；`uv sync --locked`；Web/CLI/导出共用 `app/service.py`。

## 2. Alembic · SQLite batch 模式与旧库升级

- 文档：https://alembic.sqlalchemy.org/en/latest/batch.html
- 查阅时间：2026-12-01。
- 借鉴：SQLite 使用 `render_as_batch=True`；对只有旧 `records` 表的数据库先 `stamp 0001`，再升级到 `0002`，避免直接覆盖旧数据。
- 本仓实现：`migrations/env.py` 尊重传入的 `sqlalchemy.url`；`migrations/versions/0002_warm_intro_workbench.py` 显式建表和索引；`tests/test_migrations.py` 在临时旧库上跑完整升级并核对旧记录保留。

## 3. OpenAI 兼容 Chat Completions · 模型边界

- 文档：https://platform.openai.com/docs/api-reference/chat
- 查阅时间：2026-11-29（v0.1.1 模型设置）与 2026-12-01（双任务提示词和隐私边界）。
- 借鉴：用户自填 Base URL、模型名和 Key；保存与测试分离；结构化输出做字段校验；失败保留原文。
- 本仓实现：`warm_intro/adapters/model_api.py` 只实现最小 `/chat/completions` 调用；`prompts/warm-intro_extract.md` 区分 `terms` / `intro` 且禁止提取联系方式；测试使用 `FakeModel`，CI 不调用第三方模型。

## 4. WCAG 2.2 · 键盘与触控目标

- 文档：https://www.w3.org/TR/WCAG22/
- 查阅时间：2026-12-01。
- 借鉴：主操作触控目标至少 44×44 CSS 像素；键盘焦点可见；状态不能只靠颜色；长内容在窄屏不横向溢出。
- 本仓实现：`static/app.css` 主按钮 `min-height:44px`、`body overflow-x:hidden`、`checkchip input:focus-visible + span` 焦点环；截图覆盖 1280 / 768 / 390，指标记录 `scrollWidth == innerWidth`。

## 依赖许可

FastAPI（MIT）、Uvicorn（BSD-3-Clause）、Jinja2（BSD-3-Clause）、SQLAlchemy（MIT）、Alembic（MIT）、Pydantic（MIT）、Typer（MIT）、cryptography（Apache-2.0 / BSD-3-Clause）、httpx（BSD-3-Clause）。无第三方图片、字体或数据集；界面使用系统字体，头像和状态标记均为 CSS 绘制。
