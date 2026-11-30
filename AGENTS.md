# AGENTS

本仓遵守 `docs/PRODUCT_STANDARD.md`（《新项目立项与商用交付标准 v1.3》）。

- 业务规则只在 `domain/` 的纯函数；Web、CLI 和导出共用 `app/service.py` 的工作台、详情和 `build_exports()`。
- 联系方式边界由 `domain/intro.py` 统一决定：成员列表、成员详情、配对队列、配对详情和普通导出只用 `mask_email()` / `mask_phone()`；完整值只允许由 `contact_block()` 在双方同意且草稿有效时进入草稿页和 `drafts/*.md`。
- 不要把 `a_contact` / `b_contact` 改成完整联系方式；它们必须始终是掩码。草稿详情才追加联系方式块。
- AI 只给字段候选和引荐措辞，不接收联系方式，不直接写正式记录；用户确认后走原表单和原有状态机。
- 所有会改变配对/草稿的动作必须检查 `base_revision`；旧页面返回 409，不自动合并。
- 第三方参考只记思路，不复制代码、历史或整套界面。
- 提交前：`uv run ruff check .`、`uv run mypy warm_intro`、`uv run pytest --cov=warm_intro --cov-report=term-missing`。
- 发布前还要跑空库迁移、`export --out examples`、Docker health 和截图；真实模型 Key 不由开发者代验。
