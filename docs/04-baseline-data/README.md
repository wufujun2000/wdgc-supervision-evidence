# 危大工程基线数据目录说明（`docs/04-baseline-data/`）

## 1. 当前有效基线参考：`standard_nodes_215_v20261130.json`

- **唯一有效节点基线**：[`standard_nodes_215_v20261130.json`](./standard_nodes_215_v20261130.json)（215 条节点：`14 V / 201 P`；施工准备 `87` / 施工过程中 `98` / 验收阶段 `30`）。
- **数据来源与可靠性**：严格从 [`docs/00-source-materials/2026-11-30/`](../00-source-materials/2026-11-30/) 下 11 册《附录 A-1 ~ A-11》表格逐条抽取生成（避开《研究报告》第 4 章正文错位），留存映射已落实项目负责人 2026-12-01 拍板的 **选项 B**（14 条 `V` 类 5 年＋永久、30 条 `03 验收阶段` `P` 类加保 5 年、171 条普通 `P` 类 3 年），并通过双层独立全量逐字复审。
- **协同仓可读对照版本**：[`wdgc-supervision-evidence-collab/baseline/domain-rules/02-危大工程215条标准采集节点参考清单.md`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/02-危大工程215条标准采集节点参考清单.md)。
- **开发使用约定（`DEC-001` / `DEC-003`）**：用于平台管理端初始化录入或 `B4` 导入工具参考；在方案甲（平台全局基线＋租户继承扩展 `A-册-E序`）下，系统仍只存储后台手工标注的 `V`/`P` 值，不做规则自动推导。

## 2. 历史旧文件归档 `_archive/`（已废止，禁止用于 B1~B6 新契约开发）

以下 10 份旧 JSON 文件均属已废止的 **`347 节点 + ★/△ + PRD v2.4`** 历史基线（依协同仓 `DEC-001` 作废），已于 **2026-12-05** 统一通过 `git mv` 归档至 `_archive/`（内容未改），并由仓库根目录 [`.rgignore`](../../.rgignore) 屏蔽 Agent 默认检索（旧脚本与历史文档中指向 `docs/04-baseline-data/<旧文件名>.json` 的路径对应 `_archive/<同名文件>`）：

- `hazard_nodes_seed.json`、`metadata_and_forms_dictionary.json`、`validation_report.json`、`prd_consistency_report.json`
- `source_data_review_log.json`、`source_review_decisions.json`
- `backfill_auto_confirmed.json`、`backfill_ambiguous.json`、`backfill_conflicts.json`、`backfill_mapping_report.json`
