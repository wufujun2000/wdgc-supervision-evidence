# 危大工程监理履职证据链系统（`wdgc-supervision-evidence` 工程代码仓）

危大工程监理履职证据链系统面向监理企业、项目总监（`SZ`）、专业监理工程师（`SP`）与现场监理员（`SA`），围绕施工现场危大工程监理履职过程提供数字影像实拍留痕、对象级不可静默删改存证（`SHA256` ＋ 服务端 UTC 毫秒时间戳 ＋ WORM 保护）、隐患随节点闭环、总监批注审阅及证据包归档能力。

---

## 一、双仓协作架构与权威真值索引

本项目实行**工程代码仓与跨团队协同仓分离**：

1. **独立协同仓库（`wdgc-supervision-evidence-collab`，唯一事实来源 SSOT）**：
   - 存放最新已拍板决议（`baseline/decisions/DEC-001~005`，其中 **`DEC-005`** 为当前一期业务边界与口径总定调最高准绳）；
   - 存放现行 PRD（`product/prd/`）、双端交互原型（`product/prototype/`）与多轮评审记录（`reviews/`）。
2. **本仓库（`wdgc-supervision-evidence`，工程代码仓，仅技术开发＋第三方专家评审访问）**：
   - **后端底座**（`src/backend/`）：Python 3.12 + FastAPI + SQLAlchemy 2.x + Alembic 单头迁移 + Redis；
   - **平台管理后台**（`src/platform-web/`）：Vue 3 + TypeScript + Element Plus；
   - **微信小程序与 H5 端**（`src/mp-app/`）：uni-app Vue 3 + TypeScript + `wot-design-uni`（`@wot-ui/ui`）+ Alova；
   - **PC 企业工作台**（`src/tenant-web/`，待协同仓定稿冻结交接后接入）：React 18 + TypeScript + Ant Design 5。

---

## 二、开发 / 评审 Agent 必读入口

| 顺序 | 文档 / 目录 | 说明 |
| :---: | :--- | :--- |
| 1 | [`AGENTS.md`](./AGENTS.md) | 工程代码仓双仓铁律与目录读写边界（必读） |
| 2 | [`../wdgc-supervision-evidence-collab/baseline/decisions/`](../wdgc-supervision-evidence-collab/baseline/decisions/) | `DEC-001`~`DEC-005`（**`DEC-005` 最高权威**：215 标准节点/11 类、极简四态、相机强制实拍、删监控 90 天） |
| 3 | [`docs/03-architecture/ADR-001-tenant-identity-and-authorization.md`](./docs/03-architecture/ADR-001-tenant-identity-and-authorization.md) & [`ADR-002`](./docs/03-architecture/ADR-002-evidence-contract-and-node-library.md) | 三层身份与多租户权限架构、215 标准节点库与证据链契约架构决议 |
| 4 | [`docs/07-contracts/prd-v3-ch6-evidence-contract.md`](./docs/07-contracts/prd-v3-ch6-evidence-contract.md) | B6 契约生成器自动化产物（**禁止手改**，同源自 `src/backend/evidence_contract/`） |
| 5 | [`docs/README.md`](./docs/README.md) | 工程仓完整文档目录与历史归档边界说明 |

> 注：原 [`docs/02-prd/`](./docs/02-prd/)（PRD v2.4 / 347 节点 / 12 类）与 [`docs/06-collaboration/`](./docs/06-collaboration/)（2026-12-02 已冻结只读）均已作废或归档，不再作为现行开发或评审依据。

---

## 三、仓库物理结构

```text
wdgc-supervision-evidence/
├── AGENTS.md                         # 双仓协作与只读边界规范
├── src/
│   ├── backend/                      # FastAPI + Alembic + evidence_contract（B1/B6 SSOT）
│   ├── platform-web/                 # 平台管理端（Vue3 + TS + Element Plus，端口 5173）
│   └── mp-app/                       # 现场采集小程序/H5（uni-app Vue3 + TS + wot-design-uni）
├── vendor/                           # 上游参考骨架（只读，禁改）
├── deploy/dev/                       # 开发隔离 MySQL 3307 / Redis 6380 / Nginx 8080 配置
├── docs/
│   ├── README.md                     # 文档索引与历史归档说明
│   ├── 01-review-reports/            # 第三方专项/代码/安全评审报告（旧 PRD 评审已归档 _archive/）
│   ├── 02-prd/                       # 【历史留档】PRD v1~v2.4（已作废）
│   ├── 03-architecture/              # 架构设计、ADR-001/002、环境隔离与双环境配置规范
│   ├── 04-baseline-data/             # 215 标准节点基线 JSON（standard_nodes_215_v20261130.json）与历史脚本产物
│   ├── 05-verification/              # 工程验收、回归测试与专题验证报告
│   ├── 06-collaboration/             # 【2026-12-02 已冻结只读】历史协作工单归档
│   ├── 07-contracts/                 # B6 自动生成第 6 章数据与存储契约（只读）
│   └── 99-session-handoff/           # 非权威跨会话交接指针（tech/ 与 expert/ 物理隔离）
└── scripts/
    └── generate_prd_ch6_contract.py  # B6 契约生成与 --check 零漂移校验脚本
```

---

## 四、常用本地工程与校验命令

```bash
# 1. 后端迁移与测试（需处于 src/backend，始终附加 < /dev/null 避免 PTY 挂起）
cd src/backend
.venv/bin/alembic heads
.venv/bin/pytest -q < /dev/null
.venv/bin/ruff check app tests evidence_contract

# 2. B6 契约重生成与零漂移门禁
cd ../..
src/backend/.venv/bin/python scripts/generate_prd_ch6_contract.py --check

# 3. 平台管理端（src/platform-web）
cd src/platform-web && npx vitest run && npx vue-tsc --noEmit && npm run build

# 4. 移动端小程序 / H5（src/mp-app）
cd ../mp-app && npx vue-tsc --noEmit && npm run build:mp-weixin && npm run build:h5

# 5. 本地测试库迁移与临时基线初始化（DEC-005 §五，仅限 dev / wdgc_supervision_test，严禁用于生产）
cd ../backend && .venv/bin/alembic upgrade head
cd ../.. && src/backend/.venv/bin/python scripts/seed_test_baseline_v09.py --env dev
src/backend/.venv/bin/python scripts/seed_test_baseline_v09.py --env dev --execute --confirm wdgc_supervision_test
```
