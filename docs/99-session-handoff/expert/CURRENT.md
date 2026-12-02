# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-02（工程仓 `main` `076c4f7`＋目录治理提交前夕 ／ 协同仓 `main` `19f25c6`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`076c4f7`
  - `2a6fb39`：已合并 `feat/t01-auth-d1-b1-b6`（`T-01~T-04/T-08`＋D1/B1/B6，经 [`4aaf288` 复验报告](../01-review-reports/E-review-D1-B1B6-T01T08-recheck-2026-12-02.md) `Approve`；Alembic 单头 `d0e1f2a3b4c5`；B6 第 6 章 SSOT 指纹 `e499750f9e3a0299555a4858ffb26caeb72ae99df7b9a93038d3b5ca8c872c88`）。
  - `076c4f7`：已合并 `chore/test-database-rename`（开发测试与生产数据库配置隔离，经 [`a5073b2` 复验报告](../01-review-reports/E-review-dual-env-db-isolation-recheck-2026-12-02.md) `Approve`）。
  - `docs/06-collaboration/`：已于 2026-12-02 冻结为只读历史归档（不再使用）。
- **协同仓 `main`**：`19f25c6`
  - `e45a843`：已落盘 [`03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)，PRD 第二段已按方案 1 解锁。
  - `19f25c6`：产品已提交 `01-tenant-identity-auth` 首轮回应 [`r1-20261202-product.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261202-product.md) 与修订版 PRD 第一段（尚待专家与技术复核）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`工程仓 AGENTS.md`](../../AGENTS.md) ＋ 协同仓 `AGENTS.md`（优先按其 §3 优先级读真值）
2. 协同仓全局看板：[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)
3. 协同仓决策基线：`DEC-001`~`DEC-004` 与 [`03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)
4. 待复核产品交付：[`r1-20261202-product.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261202-product.md) ＋ [`01-tenant-identity-auth.md`](../../../wdgc-supervision-evidence-collab/product/prd/01-tenant-identity-auth.md)
5. 工程仓近期复验基线：[`E-review-D1-B1B6-T01T08-recheck-2026-12-02.md`](../01-review-reports/E-review-D1-B1B6-T01T08-recheck-2026-12-02.md)、[`E-review-dual-env-db-isolation-recheck-2026-12-02.md`](../01-review-reports/E-review-dual-env-db-isolation-recheck-2026-12-02.md)

## 3. 当前高优未闭环待办（4 条）

1. **独立复核 PRD 第一段产品 r1 回应（`19f25c6`）**：逐条核对 `E-01~E-05`、`T-01~T-09` 及与 `2a6fb39` 工程实现的一致性；复核须先输出结论请项目负责人确认后再写 `r2-*-expert.md` 并推进关闭 `r1`。
2. **等待 PRD 第二段提交并开展首轮独立评审**：重点核查第 6 章是否与 `baseline/domain-rules/03-...` 只读副本零漂移、30 条验收 P 类选项 B 加保、双 `00` 目录裁决及 215 节点引用一致。
3. **持续跟踪工程侧非阻塞项**：① `src/mp-app/src/api/module_system/auth.ts:113` 小程序联调补传 `login_code`（`C4` 选项 A）；② `M5`（4 项低风险优化留待 B2/B3）；③ `D2` FastapiAdmin 选型 ADR。
4. **规则授权补档提醒**：若项目负责人确认授权修订工程仓 `AGENTS.md`，可补充 `docs/06-collaboration/` 冻结与 `docs/99-session-handoff/` 互不越界条款。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase`（工程仓工作区保留既有的未跟踪 `.workbuddy-ai/`，提交时绝不使用 `git add .` 或触碰该目录）。
- 本机当前无 Docker，且默认 Anaconda Python 缺少 `fastapi`/`alembic`：可本地实跑 `scripts/generate_prd_ch6_contract.py --check`、`pytest -q --noconftest` 纯 Python 用例、SQLAlchemy 方言编译与 ISOLATED SQLite FK 验证；需要 Docker/MySQL 8.0/FastAPI 的全量测试须严格标注“技术侧自报（待 CI / 真实环境复验）”，严禁混写为本机实跑结果。
- 涉及历史遗留的 `docs/06-collaboration/` 与协同仓 `_archive/` 默认不扫描；`reviews/` 与报告只追加，不覆写他人正文。
