# ADR-003：D2 底座框架 FastapiAdmin 选型与工程演进基线

> **状态**：已拍板并落地（补档记录 `2026-11-12` 选型评估与 `2026-11-16` 原生底座验收结论，并校准至当前 `DEC-001`~`DEC-005`、`ADR-001`、`ADR-002` 与协同仓 `AGENTS.md §7.1` 口径）  
> **选型拍板 / 补档日期**：`2026-11-12` 选定底座，`2026-11-16` 完成原生验收，`2026-12-09` 补档归位（对应飞书任务看板 `T-0012`）  
> **上游底座锚点**：`FastapiAdmin v3.2.0`（commit `6828ba16a5c14fbce8479fe1b09b9e8d6ee540c2`，MIT License）  
> **关联基线**：[`rbac-framework-comparison-report.md`](./rbac-framework-comparison-report.md)、[`fastapiadmin-baseline-acceptance.md`](../05-verification/fastapiadmin-baseline-acceptance.md)、[`ADR-001-tenant-identity-and-authorization.md`](./ADR-001-tenant-identity-and-authorization.md)、[`ADR-002-evidence-contract-and-node-library.md`](./ADR-002-evidence-contract-and-node-library.md)

---

## 1. 背景与决策目标

本项目启动阶段需要一套可长期演进的 FastAPI 异步后端与后台管理基础底座，以支撑后续危大工程监理履职留痕系统的多租户隔离、平台治理工作台及标准化增删改查交付。围绕候选开源脚手架 **FastapiAdmin v3.2.0 (`6828ba1`)** 与 **RuoYi-FastAPI v2.0.0**，技术团队在 [`rbac-framework-comparison-report.md`](./rbac-framework-comparison-report.md) 建立了面向 AI Agent 协同开发的评估维度，并于 `2026-11-16` 在本地隔离环境完成了原生底座的功能与测试验收（[`fastapiadmin-baseline-acceptance.md`](../05-verification/fastapiadmin-baseline-acceptance.md)）。

本 ADR 正式锁定 D2 底座选型决议、上游边界、工程仓加固演进里程碑，以及自 `2026-11-12` 以来已被新决策替代的早期设想口径，避免后续开发者误读早期评估报告中的阶段性描述。

---

## 2. 选型决议（D2）

### 2.1 选定方案与归属边界

1. **后端工程底座（`src/backend/`）**：选定 **FastapiAdmin v3.2.0（`6828ba1`）** 作为起点，采用 **FastAPI + SQLAlchemy 2.0 异步会话（`AsyncSession`）+ Alembic 迁移 + Pydantic v2 + Redis** 技术栈，延续其 `Controller / Service / CRUD / Model / Schema` 分层规范。
2. **平台管理端底座（`src/platform-web/`）**：延续 FastapiAdmin 自带的 **Vue 3 + TypeScript + Vite + Element Plus** 管理台底座，仅服务平台运营治理域（租户开通/冻结、Owner 转移、平台节点库与系统级运维）。
3. **综合评估依据**：
   - 在 `rbac-framework-comparison-report.md` 的 Agent Vibe Coding 适配度评分中，FastapiAdmin 以 **8.40** 高于 RuoYi-FastAPI（**7.91**），经事务原子性与权限并发加固后综合适配度进一步提升（报告预估 8.85+）。
   - `2026-11-16` 原生底座验收（[`fastapiadmin-baseline-acceptance.md`](../05-verification/fastapiadmin-baseline-acceptance.md)）通过全部 `560 passed` 基准测试，本地 MySQL 基线库 `wdgc_supervision`（44 张原生基线表）及 12 项核心模块验证通过，MIT 开源协议对商业与科研交付无合规阻塞。

### 2.2 对上游原生机制的保留与主动裁剪

选型确认“**取其工程结构，不照搬其默认租户/数据权限模型**”：

| 维度 | 上游原生能力 | 本项目工程仓处置策略 |
| :--- | :--- | :--- |
| 异步分层与基础系统模块 | 菜单、角色、字典、参数、系统版本、任务调度/日志等 `sys_*` / `task_*` 基础表与 CRUD 范式 | **保留并纳入 Alembic 单头治理** |
| 部门驱动通用数据权限 | `sys_dept` 树形通用数据范围模型 | **不作为危大工程业务隔离主轴**；业务域改由 `ADR-001` 定义的 `sys_user` → `biz_tenant_member` → `biz_project_member` 三层身份模型与责任范围表 `biz_project_member_hazard` 显式驱动 |
| 平台端与租户端域混用风险 | 上游面向单后台设计，未区分平台超管域与租户企业域 | **强制物理分端与逻辑双向域隔离**：后端拦截在职租户成员分配平台角色、平台菜单分配及端权混淆；平台端（`src/platform-web/`）仅承接平台域治理 |
| 上游参照代码管理 | `vendor/` 参照目录与上游代码习惯 | **严禁直接修改 `vendor/`**；所有业务模型、契约与加固代码统一收敛在 `src/backend/` 与各端源码中 |

### 2.3 未选方案对比

- **RuoYi-FastAPI v2.0.0（不选型）**：虽然提供了较多国内常见后台参考模块，但在本项目强调的统一异步 ORM 范式、Agent 面向契约修改的局部简洁性及综合评分（7.91 vs 8.40）上低于 FastapiAdmin；其优势项（如部分安全/测试思路）已通过后续底座加固测试吸纳，无需引入完整 RuoYi 代码体量。

---

## 3. 早期报告（`2026-11-12`）与现行拍板口径对齐说明

[`rbac-framework-comparison-report.md`](./rbac-framework-comparison-report.md) 撰写于项目启动早期，其 §9 中包含若干当时的前置设想，现已由协同仓 `DEC-001`~`DEC-005`、`AGENTS.md §7.1` 与工程仓 `ADR-001` / `ADR-002` 正式替代，开发与评审一律以**现行拍板口径**为准：

| 主题 | `2026-11-12` 评估报告早期描述（已作废） | 现行权威拍板口径 | 权威依据 |
| :--- | :--- | :--- | :--- |
| 租户端（`tenant-web`）UI 栈 | 曾提及 `React + shadcn/ui` | **React 18 + TypeScript + Vite + Tailwind CSS（仅布局）+ Ant Design 5 + ECharts** | 协同仓 `AGENTS.md §7.1`、`DEC-001` |
| 移动端（`mp-app`）UI 栈 | 当时尚未锁定 | **uni-app CLI（Vue 3 + TypeScript + Vite）+ `wot-design-uni`（`@wot-ui/ui`）+ 标准 Flex/SCSS** | 协同仓 `AGENTS.md §7.1`、`src/mp-app/` |
| 危大工程类别与标准节点数 | 曾提及 `01~12` 类及早期节点集 | **215 条标准节点** + **`01~11` 危险类别 + `00_非清单影像`**（无 `12` 类；旧 347 节点冻结作历史对照） | `DEC-004`、`DEC-005`、`ADR-002` |
| 一期业务边界与 AI/扩展能力 | 曾提及 Agno 多模态视觉分析等扩展设想 | **一期严控监理机构内部履职留痕**；不包含 AI 视觉自动识别、区块链存证、五方外协账号及监控 NVR 接入 | `DEC-001`、`DEC-005` |
| 证据数据与文档存储契约 | 早期提及 `sys_file_info` 式通用附件设想 | 统一受 `src/backend/evidence_contract/` 机器生成契约 [`prd-v3-ch6-evidence-contract.md`](../07-contracts/prd-v3-ch6-evidence-contract.md) 约束；对象存储 WORM 候选为 **阿里云 OSS / 雨云 ROS Object Lock（待真机 PoC 实测选型）** | `ADR-002`、`DEC-005` |

---

## 4. 选型后工程加固演进里程碑（截至 2026-12-09）

在确定 FastapiAdmin 底座后，工程仓已完成五轮关键重构与加固，使底座从原生原型进化为可承载真实危大工程留痕业务的主线基线：

1. **三层身份、租户隔离与会话加固（`ADR-001` / `4226c36`）**：建立 `sys_user` / `biz_tenant_member` / `biz_project_member` 体系、租户 Owner 唯一性约束与转移审计、企业冻结联动登录拦截。
2. **证据契约生成与平台节点库（`ADR-002` / `2a6fb39`）**：引入 `src/backend/evidence_contract/` 与 `scripts/generate_prd_ch6_contract.py`（当前版本 `2026-12-03-dec005-v2`），落地平台节点库版本化快照与项目基线锁版。
3. **安全复验与 `DEC-005` 预适配（`076c4f7` / `4b226f8` / `d7cf626`）**：补齐平台端节点库工作台（`FaWorkbench`）、测试节点库基线脚本 `scripts/seed_test_baseline_v09.py` 与平台菜单双轨治理。
4. **前置技术债清零与在监项目 `relock`（`T-0009` / `ee75a5b`）**：落实专家 `4ef4d93 §5` 7 项建议（含 `biz_project_node` 条件乐观锁、`RESTRICT` 外键、停用用户 `refresh_token` 拦截、双向域隔离防呆）、解锁 `.mp4` / `50MB` 与 `EVIDENCE_*` 细粒度上传策略、落地在监项目基线换锁（`relock`）与建项自动锁版；Alembic 单头已演进至 **`b4c5d6e7f8a9`**。

---

## 5. 长期工程约束

1. 所有对 FastapiAdmin 原生系统模块或权限中间件的调整，必须同步经过工程仓回归测试与 Alembic 迁移校验（单头演进，禁止双头分叉）。
2. 平台端（`src/platform-web/`）与租户端（后续 `src/tenant-web/`）保持组件库与构建目录物理隔离，严禁将 Element Plus 与 Ant Design 5 跨端混用。
3. 本 ADR 作为 D2 选型最终档案；后续若涉及对象存储 WORM（OSS vs ROS）拍板或第三方基础设施重大替换，应另立后续编号 ADR，不回退修改已定锚点。
