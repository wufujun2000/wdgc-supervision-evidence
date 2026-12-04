# `docs/02-prd/`【已作废｜2026-12-04 冻结为只读历史归档】

> **冻结声明（2026-12-04）**  
> 本目录承载的是 **PRD v1.0～v2.4 时期（347 节点 / 12 类、工地监控 90 天等旧口径）** 的历史产品需求文档。上述口径已被独立协同仓库 `wdgc-supervision-evidence-collab` 中的 **PRD 3.0** 及权威裁决 **`baseline/decisions/DEC-005`（2026-12-03，最高准绳）** 全面取代。本目录自 **2026-12-04** 起正式**冻结为只读历史归档**，仅供历史演进溯源，严禁作为现行开发或评审依据。

---

## 一、冻结纪律（所有角色与 Agent 必守）

1. **严禁新增或修改本目录文件**：不得向本目录新增任何 PRD 版本或修订既有历史文件。
2. **严禁把协同仓 3.0 PRD 复制或同步到本目录**：协同仓是需求与业务口径的唯一事实来源（SSOT），工程仓保留副本必然造成“双头维护、互相漂移”。
3. **AI Agent 默认禁止扫描与读取本目录**：所有 AI Agent 在日常开发与评审中默认禁止扫描、读取本目录内容；仅当人类成员明确指定做历史演进溯源时才可读取。仓库根目录已配置 `.rgignore` 屏蔽检索。
4. **原地保留不删除**：历史文件原地保留，是为了保证 `docs/01-review-reports/` 中历史评审报告的相对链接继续有效。

---

## 二、新入口分流指引（请按现行真值位置查阅）

| 需求 / 契约类型 | 现行权威存放位置 | 说明 |
| :--- | :--- | :--- |
| **现行 PRD 与交互原型** | 协同仓 [`../wdgc-supervision-evidence-collab/product/prd/`](../../wdgc-supervision-evidence-collab/product/prd/) 与 `product/prototype/` | 3.0 分模块 PRD 与双端交互原型唯一真值 |
| **业务口径与重大决策** | 协同仓 `baseline/decisions/`（`DEC-001`～`DEC-005`）与 `baseline/domain-rules/` | **`DEC-005`** 为现行一期业务边界最高准绳 |
| **数据与存储契约（B6）** | [`../07-contracts/prd-v3-ch6-evidence-contract.md`](../07-contracts/prd-v3-ch6-evidence-contract.md) | 由 `scripts/generate_prd_ch6_contract.py` 自动生成，禁止手改 |
| **标准节点机器基线** | [`../04-baseline-data/standard_nodes_215_v20261130.json`](../04-baseline-data/standard_nodes_215_v20261130.json) | 215 条标准节点 / 11 类（已取代旧 347 节点 / 12 类） |
| **开发冻结交接版本** | 协同仓 `handoff/<模块名>-v<版本号>` Tag | 工程仓仅记录所消费的 Tag 或 commit hash，不搬运 PRD 全文 |

---

## 三、本目录历史文件清单与遗留脚本说明

本目录共保留以下 6 份历史文档：

- `PRD_v1.0_正式版.md`
- `PRD_v2.0_架构对齐版.md`
- `PRD_v2.1_评审闭环版.md`
- `PRD_v2.2_评审整改中.md`
- `PRD_v2.4_基线冻结版.md`
- `PRD_版本演进说明_v1.0至v2.4.md`（注：该文件第 8 行“当前有效版本 = `PRD_v2.4_基线冻结版.md`”的表述**已失效**）

> **遗留脚本停用说明**：`scripts/generate_prd.py` 与 `scripts/validate_prd_consistency.py` 为 PRD v2.4 生成与一致性校验链的遗留脚本，**已停用**，请勿再运行。
