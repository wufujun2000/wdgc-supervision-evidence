# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-02（工程仓 `main` `fbc710a`〔紧邻 `fd3d9c2`〕／ 协同仓 `main` `86db5eb`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`fbc710a`（最新仅技术刷新其自属 `tech/CURRENT.md`）
  - `2a6fb39`：已合并 `feat/t01-auth-d1-b1-b6`（`T-01~T-04/T-08`＋D1/B1/B6，经 [`4aaf288` 复验报告](../01-review-reports/E-review-D1-B1B6-T01T08-recheck-2026-12-02.md) `Approve`；Alembic 单头 `d0e1f2a3b4c5`；B6 第 6 章 SSOT 指纹 `e499750f9e3a0299555a4858ffb26caeb72ae99df7b9a93038d3b5ca8c872c88`）。
  - `076c4f7`：已合并 `chore/test-database-rename`（开发测试与生产数据库配置隔离，经 [`a5073b2` 复验报告](../01-review-reports/E-review-dual-env-db-isolation-recheck-2026-12-02.md) `Approve`）。
  - `6f0beba`＋`fd3d9c2`：已冻结 `docs/06-collaboration/` 为只读历史归档、启用 `docs/99-session-handoff/` 双角色隔离指针，并经负责人二次特别授权写入工程仓根目录 [`AGENTS.md`](../../AGENTS.md)。
- **协同仓 `main`**：`86db5eb`
  - `e45a843`：已落盘 [`03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)，PRD 第二段已解锁。
  - `19f25c6` / `721d818`：产品已提交 `01-tenant-identity-auth` 首轮回应 [`r1-20261202-product.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261202-product.md) 与修订版 PRD 第一段三件套，待专家优先复核。
  - `0241f9b` / `86db5eb`：已补齐提纯基线 [`RULE-04`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/04-现场采集技术指引、法定履约单据与出证口径.md) 与顶层只读原件参考区 [`reference-materials/`](../../../wdgc-supervision-evidence-collab/reference-materials/README.md)（18 份 `0.82 MB`，AI Agent 默认禁扫），并同步更新协同仓 `AGENTS.md`、`README.md`、`STATUS.md`。
- **本机 OpenViking**：已按负责人拍板方案 1 清理 5 条过时实体并刷新 `wdgc双仓治理与权威基线.md`。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`工程仓 AGENTS.md`](../../AGENTS.md) ＋ [`协同仓 AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)（按 §3 优先级读真值，默认禁扫 `reference-materials/` 二进制原件与 `_archive/`）
2. 协同仓全局看板：[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)
3. 协同仓权威基线：`DEC-001`~`DEC-004` 与 `RULE-01`~`RULE-04`（含 [`03-...`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)、[`04-...`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/04-现场采集技术指引、法定履约单据与出证口径.md)）
4. **本轮头号待审交付**：[`r1-20261201-tech.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261201-tech.md)、[`r1-20261201-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261201-expert.md)、[`r1-20261202-product.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261202-product.md)（`19f25c6`），以及修订后的 [`01-tenant-identity-auth.md`](../../../wdgc-supervision-evidence-collab/product/prd/01-tenant-identity-auth.md)、[`规则溯源表`](../../../wdgc-supervision-evidence-collab/product/prd/01-tenant-identity-auth-规则溯源表.md)、[`页面清单与交互要点`](../../../wdgc-supervision-evidence-collab/product/prd/01-tenant-identity-auth-页面清单与交互要点.md) 与 [`changelog.md`](../../../wdgc-supervision-evidence-collab/product/changelog.md)
5. 工程仓近期复验基线：[`E-review-D1-B1B6-T01T08-recheck-2026-12-02.md`](../01-review-reports/E-review-D1-B1B6-T01T08-recheck-2026-12-02.md)、[`E-review-dual-env-db-isolation-recheck-2026-12-02.md`](../01-review-reports/E-review-dual-env-db-isolation-recheck-2026-12-02.md)

## 3. 当前高优未闭环待办（3 条）

1. **【新会话首要任务】独立复核产品 PRD 第一段 r1 回应（`19f25c6`）**：逐条核对产品对 `E-01~E-05`、`T-01~T-09` 的真实落文（覆盖主 PRD、规则溯源表、页面清单与交互要点、25 条验收用例编号对齐，以及与 `2a6fb39` 工程实现和 `DEC-001~003` 的一致性）；**先向项目负责人大白话汇报独立评审结论并确认，再决定是落盘 `r2-*-expert.md` 并通知技术团队复核 `T-01~T-09` 闭环，还是退回产品补齐**（负责人已暂缓派发技术复核，先等专家把关）。
2. **待产品推进 PRD 第二段后开展首轮独立评审**：核查第 6 章与 `RULE-03` 零漂移、30 条验收 P 类选项 B 加保、双 `00` 目录裁决、`RULE-02`/`RULE-04` 对齐及一期 MVP 裁剪；另视进度提醒同步更新 `product/README.md`（附录 A.2 及权限表补 `reference-materials/` 与 `RULE-04`）。
3. **持续跟踪工程侧非阻塞项**：① `src/mp-app/src/api/module_system/auth.ts:113` 小程序联调补传 `login_code`（`C4` 选项 A）；② `M5`（4 项低风险优化留待 B2/B3）；③ `D2` FastapiAdmin 选型 ADR。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase`（工程仓工作区保留既有的未跟踪 `.workbuddy-ai/`，提交时绝不使用 `git add .` 或触碰该目录）。
- 本机当前无 Docker，且默认 Anaconda Python 缺少 `fastapi`/`alembic`：可本地实跑 `scripts/generate_prd_ch6_contract.py --check`、`pytest -q --noconftest` 纯 Python 用例、SQLAlchemy 方言编译与隔离 SQLite FK 验证；需要 Docker/MySQL 8.0/FastAPI 的全量测试须严格标注“技术侧自报（待 CI / 真实环境复验）”，严禁混写为本机实跑结果。
- 默认禁止主动扫描协同仓 [`reference-materials/`](../../../wdgc-supervision-evidence-collab/reference-materials/README.md) 二进制原件、`reviews/**/_archive/`、工程仓冻结目录 `docs/06-collaboration/` 以及技术专属指针 `docs/99-session-handoff/tech/`；`reviews/` 与评审报告仅只追加，绝不覆写他人正文。
