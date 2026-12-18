# 项目文档中心（`docs/README.md`）

本文件记录工程仓 `docs/` 各子目录定位、现行有效基线与历史归档边界。工程总入口请见根目录 [`README.md`](../README.md)。

---

## 一、现行有效基线与协同唯一真值

| 维度 | 当前状态与真值位置 | 说明 |
| :--- | :--- | :--- |
| **最高业务裁决** | 协同仓 `baseline/decisions/DEC-001` ~ `DEC-005` | **`DEC-005`（2026-12-03）为最高准绳**：215 标准节点/11 类、极简四态、相机强制实拍、删除工地监控 90 天分支 |
| **现行 PRD 与原型** | 协同仓 `product/prd/` 与 `product/prototype/` | 工程仓 `docs/02-prd/` 已作废留档 |
| **数据与存储契约（B6）** | [`07-contracts/prd-v3-ch6-evidence-contract.md`](./07-contracts/prd-v3-ch6-evidence-contract.md) | 由 `scripts/generate_prd_ch6_contract.py` 从 `src/backend/evidence_contract/` 自动生成，禁止手改 |
| **标准节点机器基线** | [`04-baseline-data/standard_nodes_215_v20261130.json`](./04-baseline-data/standard_nodes_215_v20261130.json) | 215 条标准节点（`A-册-序` 身份、V/P 手标、`01~11` 类别）；原 347 条旧种子仅作历史对照 |
| **架构决议（ADR-001~004）** | [`03-architecture/ADR-001-tenant-identity-and-authorization.md`](./03-architecture/ADR-001-tenant-identity-and-authorization.md)<br>[`03-architecture/ADR-002-evidence-contract-and-node-library.md`](./03-architecture/ADR-002-evidence-contract-and-node-library.md)<br>[`03-architecture/ADR-003-fastapiadmin-baseline-selection.md`](./03-architecture/ADR-003-fastapiadmin-baseline-selection.md)<br>[`03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md`](./03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md) | 统一账号/租户成员/项目任命三层模型 + 215 节点版本化快照与对象级留存规则 + D2 FastapiAdmin 底座选型 + 一期雨云 ROS 与 B304 物理／逻辑路径解耦 |
| **环境与配置治理** | [`03-architecture/environment-isolation-and-production-initialization.md`](./03-architecture/environment-isolation-and-production-initialization.md)<br>[`03-architecture/dual-environment-configuration-design.md`](./03-architecture/dual-environment-configuration-design.md) | 开发环境隔离在 MySQL 3307 / Redis 6380；生产空库初始化与秘密管理边界 |

---

## 二、目录结构与历史归档边界

```text
docs/
├── README.md                         # 本索引文档
├── 00-source-materials/              # 【只读参考】课题组原始文稿，禁绕过 baseline 直抄
├── 01-review-reports/                # 第三方代码/安全/架构评审报告（旧 PRD 评审已归档 _archive/，见其 README）
├── 02-prd/                           # 【历史归档已作废】PRD v1~v2.4（现行见协同仓 product/prd/）
├── 03-architecture/                  # ADR-001~004、环境隔离、双环境配置（system-architecture-design v1.5 含历史横幅）
├── 04-baseline-data/                 # 215 节点 JSON 基线（旧 347 节点 JSON 已归档 _archive/，见其 README）
├── 05-verification/                  # 自动化测试、专项安全加固与 DEC-005 验证报告
├── 06-collaboration/                 # 【2026-12-02 已冻结只读】已入 .rgignore，见 06-collaboration/README.md
├── 07-contracts/                     # B6 自动生成第 6 章数据与存储契约（只读）
└── 99-session-handoff/               # 非权威跨会话交接指针（tech/ 与 expert/ 互不越界）
```

---

## 三、历史目录只读与冻结红线

1. **`06-collaboration/`（2026-12-02 冻结）**：跨团队协同、PRD 评审与里程碑看板已全面迁移至独立协同仓 `wdgc-supervision-evidence-collab`，本目录严禁继续新增或修改。已由根目录 `.rgignore` 屏蔽 Agent 检索。
2. **`02-prd/` & 旧 347 节点文件（已作废）**：`PRD_v2.4_基线冻结版.md` 及 `04-baseline-data/_archive/`（10 份旧 347 节点/12 类 JSON）仅供历史演进溯源，严禁作为现行开发或评审口径。冻结与归档说明见 [02-prd/README.md](./02-prd/README.md) 与 [04-baseline-data/README.md](./04-baseline-data/README.md)，并均已由根目录 `.rgignore` 屏蔽 Agent 检索。
3. **`07-contracts/`（禁止手改）**：任何字段、命名、正则、留存修改必须修改 `src/backend/evidence_contract/` 后重跑 `python3 scripts/generate_prd_ch6_contract.py` 并通过 `--check` 校验。
4. **`99-session-handoff/`（双角色物理隔离）**：仅作跨会话导读指针，严禁作为需求或架构裁定依据；技术侧仅维护 `tech/CURRENT.md`，日常工作不得读取或修改 `expert/`。
5. **`01-review-reports/_archive/`（2026-12-05 归档）**：PRD v1~v2.5 时期 10 份旧评审报告已作废归档并由 `.rgignore` 屏蔽 Agent 检索，索引见 [01-review-reports/README.md](./01-review-reports/README.md)。
