# `docs/06-collaboration/`【已于 2026-12-02 冻结为只读历史归档】

> **冻结声明（2026-12-02 经项目负责人拍板生效）**  
> 本目录承载的是 **2026-11-27 独立协同仓库 `wdgc-supervision-evidence-collab` 启用之前** 遗留的历史跨团队协同文件、早期产品交接与复验提请。为防止**“工程仓旧文档 vs 协同仓真值（`STATUS.md` / `baseline/`）双头维护打架”**，本目录自 **2026-12-02** 起正式**冻结为只读历史归档**。

---

## 一、冻结纪律（所有角色与 Agent 必守）

1. **严禁新增文件**：不得在本目录下新建任何任务单、交接单、复验提请单或会话交接备忘。
2. **严禁继续维护历史文件**：特别是 **`work-orders-2026-11-19.md` 即日起停止更新**，既有文件仅原地保留以维持历史评审报告中相对链接有效，不得作为当前需求、排期或协同进度依据。

---

## 二、新内容四向分流指引（请按新入口操作）

| 原在本目录处理的事项 | 新权威存放位置 | 说明 |
| :--- | :--- | :--- |
| **跨团队协同、业务口径、模块评审往返与总进度** | 协同仓 `../wdgc-supervision-evidence-collab/`（`baseline/`、`reviews/<模块>/`、`STATUS.md`） | 四方协作唯一事实来源（SSOT），详见工程仓根目录 [`AGENTS.md`](../../AGENTS.md) |
| **技术团队长篇验证与送审证据** | 工程仓 [`docs/05-verification/`](../05-verification/technical-poc-verification-checklist.md) | 轻量整改说明直接写在分支 commit / PR 描述与协同仓 `STATUS.md` |
| **第三方专家独立评审与复验报告** | 工程仓 [`docs/01-review-reports/`](../01-review-reports/E-review-D1-B1B6-T01T08-recheck-2026-12-02.md) | 代码/安全/架构/数据库等工程仓门禁裁定保留于此 |
| **技术 / 专家各角色跨会话、跨设备交接** | 工程仓 [`docs/99-session-handoff/`](../99-session-handoff/README.md) | 仅维护 `tech/CURRENT.md` 与 `expert/CURRENT.md` 单文件覆写指针，互不越界 |
