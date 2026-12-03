# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-03（工程仓 `main` 基于 `bf4fec0` 刷新交接指针 ／ 协同仓 `main` `2c4647a`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`bf4fec0`（及紧随本次指针刷新提交）
  - `2a6fb39`＋`076c4f7`：第一段身份闭环＋D1/B1/B6 及双环境隔离已合入 `main`。
  - **2026-12-03 专项评审单**：[`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](../01-review-reports/E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)（按 `DEC-005` 拆分阶段一开源底座封窗安全加固 `S-01~S-05` / 权限与节点库 Bug 修复 `B-01~B-05` / 前端断点 `F-01~F-02`，与阶段二 `DEC-005` 结构就绪及 `evidence_contract` 瘦身重构）。
- **协同仓 `main`**：`2c4647a`
  - **最高准绳定调**：已落盘 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) 并完成 [`RULE-04`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/04-现场采集技术指引、法定履约单据与出证口径.md) 纠偏。
  - **PRD 第一段 `r3` 专家放行**：产品 `r2` 收口提交（`f0b2983`）已通过专家第 3 轮独立复核（[`r3-20261203-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r3-20261203-expert.md) **`Approve`**，`E-01`~`E-18` 全闭环，`r2` 两份专家单已标 `resolved`，[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md) 已刷新）；产品已获准按 `DEC-005` 与旧占位重塑护栏启动 PRD 第二段与双端原型（第 6 章暂保纯占位待新版 `RULE-03`）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`工程仓 AGENTS.md`](../../AGENTS.md) ＋ [`协同仓 AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)（严禁主动扫描 `reference-materials/` 二进制原件、`_archive/`、冻结目录 `docs/06-collaboration/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径**：[`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)（冲突时覆盖既有旧细则与 v1 `RULE-03`）
3. 协同仓看板与历史基线：[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)、`DEC-001`~`DEC-004`、`RULE-01`~`RULE-04`
4. PRD 第一段复核与技术待核入口：[`r3-20261203-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r3-20261203-expert.md)、[`r1-20261201-tech.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r1-20261201-tech.md)
5. 工程仓当前专项整改单：[`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](../01-review-reports/E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)

## 3. 当前高优未闭环待办（3 条）

1. **跟踪第一段技术联合终核闭环与第二段评审**：跟踪技术侧基于固定提交 `f0b2983` 完成 PRD 第一段文档面快速联合复核（闭环 `T-01`~`T-09` → 对 `f0b2983` 打 `handoff/01-tenant-identity-auth-v1.0` 标签 → 一次性将 `RULE-01` 升至 `v1.2`），并跟进产品按 `DEC-005` 编写的 PRD 第二段与双端原型评审（第 6 章须待新版 `RULE-03` 覆盖后嵌入）。
2. **复验技术“阶段一底座封窗加固”交付**：重点实证核验 `S-01~S-05` 安全洞封堵、`B-01~B-05` 租户列表权限与冻结清会话修复、及 `platform-web`/`mp-app` 联调断裂清理（`F-01~F-02`）。
3. **复验技术“阶段二 `DEC-005` 结构就绪与 `evidence_contract` 重建”交付**：核验 `min_duty_role` 与项目节点任务设计、`evidence_contract/` 删除 `monitor_raw` 并修复 8 处硬伤、`generate_prd_ch6_contract.py --check` 零漂移后批准覆写协同仓新版 `RULE-03` 只读副本。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase`（工程仓工作区保留既有的未跟踪 `.workbuddy-ai/`，提交时严禁 `git add .` 混入该目录）。
- 本机无 Docker 且默认 Python 缺 `fastapi`/`alembic`：可本地实跑 `evidence_contract` 纯 Python 测试与 `--check` 脚本；需要 MySQL 8.0 / FastAPI / Redis 的测试标注“技术侧自报（待 CI / 真实环境复验）”。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；评审结论按本轮定调坚持“抓大放小、实证精准、三层跨检”。
