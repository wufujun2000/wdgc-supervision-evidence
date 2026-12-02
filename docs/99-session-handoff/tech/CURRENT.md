# 技术团队会话交接指针（CURRENT）

> **维护归属**：仅限**技术开发团队 Agent** 覆写更新（专家侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/03-architecture/`、`docs/01-review-reports/`）。  
> **最后更新**：2026-12-02（对应工程仓 `main` `fd3d9c2` ／ 协同仓 `main` `86db5eb`）

---

## 1. 当前双仓水位与活跃分支

- **工程仓 `main`**：`fd3d9c2`（已合入 `feat/t01-auth-d1-b1-b6` `2a6fb39`、`chore/test-database-rename` `076c4f7`、会话交接治理 `fd3d9c2`；Alembic 单头 `d0e1f2a3b4c5`；SSOT 契约指纹 `e499750f9e3a0299555a4858ffb26caeb72ae99df7b9a93038d3b5ca8c872c88`）。
- **协同仓 `main`**：`86db5eb`（含产品 `r1-20261202-product.md` 回应、`RULE-03` B6 第 6 章定稿只读副本、`RULE-04` 现场采集指引与法定履约基线、`reference-materials/` 顶层只读参考区）。
- **活跃开发分支**：无未合并活跃分支；当前工程仓本地切在 `main`。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`AGENTS.md`](../../AGENTS.md) 与协同仓 [`AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)
2. 全局看板：协同仓 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)
3. 产品回应：协同仓 [`r1-20261202-product.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261202-product.md)
4. 领域基线：协同仓 `RULE-03`（[`03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)）与 `RULE-04`（[`04-现场采集技术指引、法定履约单据与出证口径.md`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/04-现场采集技术指引、法定履约单据与出证口径.md)）
5. 工程仓近期报告与环境规范：[`E-review-D1-B1B6-T01T08-recheck-2026-12-02.md`](../01-review-reports/E-review-D1-B1B6-T01T08-recheck-2026-12-02.md)、[`E-review-dual-env-db-isolation-recheck-2026-12-02.md`](../01-review-reports/E-review-dual-env-db-isolation-recheck-2026-12-02.md)、[`environment-isolation-and-production-initialization.md`](../03-architecture/environment-isolation-and-production-initialization.md)

## 3. 当前高优未闭环待办（4 条）

1. 协同仓 `01-tenant-identity-auth`：复核产品 `r1-20261202-product.md` 并闭环 `T-01~T-09` 及 `r1-20261201-tech.md`。
2. `mp-app` 前端联调：`src/mp-app/src/api/module_system/auth.ts:113` 调 `/wx-phone-login` 时同步传入必填 `login_code`（对齐 `C4` 选项 A）。
3. 后续开发与二段评审：参照 `RULE-02`/`RULE-03`/`RULE-04` 承接 B2/B3/B4 与 PRD 第二段技术评审。
4. 低风险延后项跟踪：`M5`（4 项优化留待 B2/B3）与 `D2` FastapiAdmin 选型 ADR 择机补档。

## 4. 本机 / 运行环境注意事项

- 启动开发测试 compose 前，须确认本地被 Git 忽略的 `src/backend/env/.env.dev` 已配齐 `DATABASE_PASSWORD` 与 `MYSQL_ROOT_PASSWORD`（旧 `wdgc-mysql-data` 卷不会自动建库/改密，禁止擅自删卷；生产库与 Redis DB 1 均未创建）。
- 未获当次明确授权禁止对真实库执行 `scripts/reset_test_data.py --execute`；本机工程仓存在 4 个未跟踪前端 `.env*` 文件勿触碰提交，环境边界见 [`docs/development-environment-setup.md`](../development-environment-setup.md)。
- 严守目录隔离：`docs/06-collaboration/` 已冻结（长篇验证放 `docs/05-verification/`）、`docs/99-session-handoff/expert/` 不读不改、协同仓 `reference-materials/` 默认不扫原件。
