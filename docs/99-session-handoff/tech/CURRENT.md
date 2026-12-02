# 技术团队会话交接指针（CURRENT）

> **维护归属**：仅限**技术开发团队 Agent** 覆写更新（专家侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/03-architecture/`、`docs/01-review-reports/`）。  
> **最后更新**：2026-12-02（初始基线预置，对应工程仓 `main` `076c4f7` ／ 协同仓 `main` `19f25c6`；待技术团队下次会话接管时直接覆写）

---

## 1. 当前双仓水位与活跃分支

- **工程仓 `main`**：`076c4f7`（已合并 `feat/t01-auth-d1-b1-b6` `2a6fb39` 与 `chore/test-database-rename` `076c4f7`；Alembic 单头 `d0e1f2a3b4c5`；SSOT 契约指纹 `e499750f9e3a0299555a4858ffb26caeb72ae99df7b9a93038d3b5ca8c872c88`）。
- **协同仓 `main`**：`19f25c6`（产品已提交 `01-tenant-identity-auth` 的 `r1-20261202-product.md` 回应，第 6 章定稿只读副本已落盘 `baseline/domain-rules/03-...`，PRD 第二段已解锁）。
- **活跃开发分支**：（待技术团队下次开工时填写或覆写）

## 2. 下一会话必读入口（5 个）

1. 工程仓根目录 [`AGENTS.md`](../../AGENTS.md) 与协同仓 `../wdgc-supervision-evidence-collab/AGENTS.md`
2. 协同仓全局看板 `../wdgc-supervision-evidence-collab/STATUS.md`
3. 工程仓近期核心报告：[`E-review-D1-B1B6-T01T08-recheck-2026-12-02.md`](../01-review-reports/E-review-D1-B1B6-T01T08-recheck-2026-12-02.md)、[`E-review-dual-env-db-isolation-recheck-2026-12-02.md`](../01-review-reports/E-review-dual-env-db-isolation-recheck-2026-12-02.md)
4. 协同仓产品回应：[`r1-20261202-product.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261202-product.md)
5. 环境隔离设计：[`environment-isolation-and-production-initialization.md`](../03-architecture/environment-isolation-and-production-initialization.md)（`docs/06-collaboration/` 已冻结，长篇送审验证证据放 `docs/05-verification/`）

## 3. 当前高优未闭环待办（待技术团队覆写认领）

1. 协同仓 `01-tenant-identity-auth`：复核产品 `r1-20261202-product.md`（`19f25c6`）并关闭 `T-01~T-09`、`r1-20261201-tech.md`。
2. `mp-app` 前端联调：`src/mp-app/src/api/module_system/auth.ts:113` 调 `/wx-phone-login` 时同步传入必填 `login_code`（对齐 `C4` 选项 A）。
3. 低风险延后项跟踪：`M5`（4 项优化留待 B2/B3）与 `D2` FastapiAdmin 选型 ADR 择机补档。

## 4. 本机 / 运行环境注意事项

- 启动开发测试 compose 前，须在本地 Git 忽略的 `src/backend/env/.env.dev` 中确认已配齐 `DATABASE_PASSWORD` 与 `MYSQL_ROOT_PASSWORD`（逻辑库用 `wdgc_supervision_test`，Redis 用 DB 2；生产库/DB 1 均未创建）。
- 严禁未经当次授权对真实库执行 `scripts/reset_test_data.py --execute` 或删卷重建；`src/backend/` 与前端测试隔离边界见 [`docs/development-environment-setup.md`](../development-environment-setup.md)。
