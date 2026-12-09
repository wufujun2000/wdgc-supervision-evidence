# 环境隔离与上线初始化规范

| 项目 | 内容 |
| :--- | :--- |
| 状态 | **已确认的开发测试治理规范；生产环境尚未初始化** |
| 编制日期 | 2026-11-29（2026-12-05 适配 `DEC-005 §五` 门禁 `G-01`） |
| 适用范围 | 开发测试与生产环境的 MySQL、Redis、配置凭证、数据库迁移、系统种子、业务基线和测试数据 |
| 适用工程 | `src/backend`、`deploy/dev`、后续生产部署配置 |
| 关联基线 | DEC-001~DEC-005、ADR-001、ADR-002（Alembic 单头 `b4c5d6e7f8a9`）；当前 schema 仍无 `data_origin` 来源列，生产环境尚未初始化 |

## 1. 目的与边界

本规范用于防止开发测试数据、配置或凭证误入生产，并规定未来生产环境的唯一初始化路径。

本规范区分两类事实：

1. **当前已经实施的开发测试治理**：MySQL 测试库更名、开发密码轮换、Redis 开发测试编号切换，以及 compose 不再保存任何应用或 root 密码字面量（均强制引用环境变量），健康检查采用容器内 `MYSQL_PWD` 执行 `SELECT 1` 真实校验连通与凭据。
2. **尚未实施的生产工作**：生产 MySQL、生产配置、生产凭证和生产 Redis 均未创建或开通。名称或编号预留不等于生产环境已经就绪。

当前后端以 `--env=dev` 启动。本规范将该本地 `dev` 运行环境归入“开发测试环境”，不因配置键名为 `dev` 而将其视为正式生产环境。

## 2. 核心原则

1. **两个库、两套配置**：开发测试与生产使用独立逻辑库和独立配置；生产使用独立账号与凭证。
2. **代码、结构、种子分别晋升**：代码只经 Git，表结构只经 Alembic，系统种子只经版本化种子文件进入生产。
3. **测试数据不晋升**：不得通过 dump/import、复制表、复制数据卷或其他方式把开发测试数据带入生产。
4. **配置不晋升**：不得复制开发测试配置到生产后简单修改地址继续使用；生产配置必须独立建立。
5. **生产从空库开始**：生产 MySQL 必须是全新空库，依次执行迁移、幂等系统种子和业务基线录入。
6. **破坏性操作单独授权**：删库、清库、重置、删除或重建数据卷，均须取得用户当次明确许可。
7. **契约与环境解耦**：`data_origin` 及业务基线录入路径遵循已拍板的 DEC-003/DEC-004 与 ADR-002，不因环境治理而私自修改业务表结构或 PRD 第 6 章契约。

## 3. 当前环境状态与命名约定

### 3.1 MySQL

| 用途 | 逻辑库名 | 当前状态 | 使用规则 |
| :--- | :--- | :--- | :--- |
| 开发测试 | `wdgc_supervision_test` | 已存在，当前后端连接此库 | 仅用于开发、测试、E2E/ADR 验证及业务基线管理端录入前的开发验证 |
| 未来生产 | `wdgc_supervision` | **不存在，仅预留名称** | 未来经本规范第 7 章单独授权初始化；不得把旧测试库改名或复制后直接当作生产 |

命名使用 `_test` 后缀，不使用需要 SQL 标识符转义的连字符 `-`。

当前开发测试容器为 `wdgc-mysql`。该容器及现有数据卷均属于开发测试环境，不是生产部署资产。

> **存量旧数据卷防坑提示（`wdgc-mysql-data`）**：`mysql:8.0` 官方镜像的 `MYSQL_DATABASE`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_ROOT_PASSWORD` 环境变量**仅在 `wdgc-mysql-data` 首次为空卷初始化时生效**。若本机已存在历史旧卷，仅修改 compose 或 `.env.dev` **不会**自动创建 `wdgc_supervision_test` 或更新容器内用户密码；须由开发者使用容器既有管理账号显式执行 `CREATE DATABASE` 与 `ALTER USER`（禁止擅自删卷以免误毁存量数据）。

### 3.2 Redis

Redis 逻辑库使用整数编号，不支持 `_test` 库名后缀。

| 用途 | 编号 | 当前状态 | 使用规则 |
| :--- | :---: | :--- | :--- |
| 开发测试 | DB 2 | 已启用，后端启动时初始化系统参数、字典、调度器等运行时键 | 仅用于开发测试 |
| 未来生产 | DB 1 | 仅预留编号；仍含原开发测试运行时键 | **不得直接视为干净生产库**；启用前必须单独决策和核验 |

当前 `wdgc-redis` 是开发测试实例。DB 1/DB 2 仅提供同一实例内的逻辑编号区分，仍共享实例、权限和实例级命令，不能防止 `FLUSHALL` 等跨编号误操作。

生产启用前必须单独拍板采用独立 Redis 实例，还是明确接受共享实例的编号隔离风险。独立实例是推荐方案；未拍板、未核验前，不得将当前 DB 1 用于生产。

### 3.3 配置

| 配置 | 当前状态 | 治理要求 |
| :--- | :--- | :--- |
| `src/backend/env/.env.dev` | 本地开发测试配置，Git 忽略 | 保存当前开发测试实际配置和凭证，不提交、不复制到生产 |
| `deploy/dev/docker-compose.yml` | 开发测试 compose，纳入 Git | 只保存可复现配置与强制环境变量引用，不保存任何应用或 root 密码字面量，健康检查亦无硬编码密码 |
| 生产后端配置 | 未创建 | 独立准备、独立凭证、独立保管；不得由 `.env.dev` 复制生成 |
| 生产部署配置 | 未创建 | 必须另行评审，不把 `deploy/dev` 当作生产 compose |

## 4. 配置与凭证管理

### 4.1 入库与本地秘密边界

- 入库文件只能包含配置结构、非秘密默认值和变量名。
- 密码、Token、私钥及生产连接地址不得写入 Git、评审文档、日志或问题反馈。
- 当前 compose 的应用密码（`DATABASE_PASSWORD`）与 root 密码（`MYSQL_ROOT_PASSWORD`）均通过 `${...:?...}` 强制环境变量引用注入，不提供密码默认值；健康检查通过容器内 `MYSQL_PWD` 执行 `SELECT 1`，避免命令行暴露或 `mysqladmin ping` 密码错假绿。
- 本地使用 compose 时，须在被 Git 忽略的 `src/backend/env/.env.dev` 中同时配置 `DATABASE_PASSWORD` 与 `MYSQL_ROOT_PASSWORD`（后端 `Settings` 已配置 `extra="ignore"`，额外 Compose 变量不影响应用启动）。
- 当前应用密码与 root 密码只保存在被 Git 忽略的 `src/backend/env/.env.dev`，不得再写回 compose 或其他跟踪文件。
- 前端既有 `.env` 文件不属于本次治理对象，仍按各自既有边界处理，不读取、不修改、不混入提交。

从仓库根目录执行开发测试 compose 命令时，必须显式加载该本地文件：

```bash
docker compose --env-file src/backend/env/.env.dev -f deploy/dev/docker-compose.yml config --quiet
```

启动开发测试基础服务的命令为：

```bash
docker compose --env-file src/backend/env/.env.dev -f deploy/dev/docker-compose.yml up -d --wait mysql redis
```

上述启动命令会改变本机 Docker 状态，仍须取得用户当次明确许可；文档中的命令不构成执行授权。

### 4.2 独立凭证

- 开发测试与生产不得共用应用账号密码。
- 生产凭证由用户或受控秘密管理机制提供，不在本文档或聊天记录中生成、展示或传递明文。
- 轮换开发测试密码时，必须同步 MySQL 账号和本地开发配置，并验证后端连接；不得为了同步配置而把新密码写入跟踪文件。
- root、Redis 管理凭证及其他未确认暴露的凭证不因应用密码轮换而自动修改。

## 5. 数据分类与唯一晋升路径

| 数据类别 | 事实来源 | 允许进入生产的方式 | 禁止方式 |
| :--- | :--- | :--- | :--- |
| 表结构与约束 | `src/backend/app/alembic/` 手写迁移链 | Git 晋升代码后执行 Alembic `upgrade head` | 从测试库反向复制表结构；依赖 dev 自动迁移生成生产表 |
| 系统种子 | `src/backend/sql/*.json` 及迁移中的版本化种子 | 随 Git 版本晋升，通过幂等初始化写入 | 从测试库导出系统表再导入生产 |
| 业务基线 | 管理端录入或经审核的来源数据（含 B1 `plat_node_baseline_version` / `plat_standard_node` 标准节点基线） | 生产初始化后通过管理端录入或审核来源导入，且**须满足 `G-01`：215 条标准节点 `min_duty_role` 人工定标并经项目负责人签认**，以正式生产基线（如 `v1.0-prod`）发布 | 复制测试企业、测试项目、测试基线版本（如 `v0.9-test-sa`）或测试节点数据 |
| 运行时测试数据 | E2E、ADR、联调和人工测试产生 | **不得进入生产** | dump/import、复制表、复制数据卷、共享生产库 |
| 环境配置与凭证 | 各环境独立配置 | 生产独立创建和保管 | 复制 `.env.dev`、复用测试密码或同步整套配置 |

当前 schema 仍无 `data_origin` 来源标记字段，不为区分来源而擅自修改业务表结构。数据盘点先通过只读分类统计完成。

## 6. 开发测试数据盘点与重置边界

### 6.1 数据盘点脚本（已实现并适配 `2a6fb39`；`2026-12-09` 已在 dev 库完成首次只读盘点）

脚本 `scripts/data_inventory.py` 已实现并同步覆盖第一段身份闭环（`sys_user_wx_binding`，绝不读取 `openid`/`unionid`）与 B1 节点库 4 表（`plat_node_baseline_version`、`plat_standard_node`、`biz_tenant_node_ext`、`biz_project_baseline_lock`）；append-only 审计表 `plat_owner_transfer_audit` / `plat_identity_audit` 不纳入清理范围。`2026-12-09`（`T-0012`）已在隔离开发库 `wdgc_supervision_test` 执行首次只读盘点并落盘脱敏聚合报告 [`test-db-data-inventory-2026-12-09.md`](../05-verification/test-db-data-inventory-2026-12-09.md)（24 表零缺失：系统种子 237/237、测试前缀链 136、未分类 261 含 `v0.9-test-sa` 216 行、`business_baseline` 0；后续新增 `biz_project_node`/`biz_project_node_review` 暂未纳入该 24 表口径）。只读命令形式（仓库根目录，使用 backend venv 解释器）：`src/backend/.venv/bin/python scripts/data_inventory.py [--format json]`（默认 dev，仅聚合输出）。脚本满足：

1. 默认只读，仅执行必要的元数据与分类所需字段查询；仅在内存分类，不输出原始行；
2. 按系统种子、业务基线、测试前缀分类统计；默认前缀 `E2E`/`ADR`/`R2`，其余前缀可由 `--test-prefix` 追加；
3. 不输出密码、Token、个人信息明细、`openid` 或未脱敏业务数据；脚本专用同步引擎显式设置 `echo=False`/`echo_pool=False`，即使开启 `DATABASE_ECHO=True` 也不会打印主键 ID 或破坏 JSON 输出；
4. 连接现有数据库执行前须确认目标环境，防止误连生产；
5. 盘点结果只用于治理决策，不自动删除或修复数据。

### 6.2 测试库重置脚本（已实现并适配 `2a6fb39`；从未执行）

- 脚本已编写并同步适配 15 步依赖安全的 子→父 删除顺序（配套聚焦测试 `src/backend/tests/test_reset_test_data.py`，仅以虚构数据与隔离 SQLite FK 测试验证）；**从未对真实库执行**。
- 物理行统计与冲突守卫口径：因脚本执行物理 `DELETE`，`_fetch_dataset` 读取**全量物理行（含 `is_deleted=1` 软删除行）**用于评估外键依赖、冲突守卫与计划/保留计数，从而避免软删子行/软删引用触发外键失败或级联误删（与 `data_inventory.py` 仅统计 `is_deleted=0` 有效行的口径不同）；同步引擎同样显式禁用 `echo=False`/`echo_pool=False`。
- 范围：仅删除被正面识别为测试数据的对象——默认 `E2E`/`ADR`/`R2` 及 `--test-prefix` 追加前缀命中的企业/用户/基线版本、经 `tenant_id` 链归属测试企业的 `biz_*` 行（含 `biz_project_baseline_lock`、`biz_tenant_node_ext`）、待删测试用户的角色关联与微信绑定（`sys_user_wx_binding`）、待删测试基线版本下的 `plat_standard_node`；按 15 步依赖安全 子→父 顺序在单事务内执行，失败整体回滚。
- 这不是整库清空：`system_seed`、`business_baseline` 与 `unclassified`（含未命中前缀的手工测试数据）以及 append-only 审计表（`plat_owner_transfer_audit`、`plat_identity_audit`）一律保留；测试命名用户被非测试/未判定租户引用时跳过（`shared_user_skipped`），测试命名基线版本被非测试/未判定租户锁版本或扩展引用时跳过该版本及其标准节点（`shared_baseline_version_skipped`）。
- 默认 dry-run 只输出聚合计数：`src/backend/.venv/bin/python scripts/reset_test_data.py`（仓库根目录，backend venv 解释器）；实际删除须同时 `--execute --confirm wdgc_supervision_test`；仅支持 dev，prod/staging/错误库名在连接前拒绝。
- Redis 不在脚本范围内：DB2 键清理与 DB1 历史键处置均为单独决策（DB1 永不可由该脚本触碰）。
- 编写脚本不等于授权运行；实际执行重置仍须取得用户当次明确许可；禁止以环境初始化为名执行 `docker compose down -v`、`docker system prune` 或未授权的数据卷删除。

### 6.3 测试库临时基线初始化脚本（`scripts/seed_test_baseline_v09.py`）

- 依据 `DEC-005 §五`，后端继续保持严格门禁（`biz_project_node` 实例化未标注 `min_duty_role` 一律返回 `409 NODE_DUTY_ROLE_UNLABELED`，绝不在代码或库默认值中隐式兜底 `SA`）。
- 为解锁开发、联调与早期真机测试，提供受控脚本 `scripts/seed_test_baseline_v09.py`（仅限 `--env dev` / `wdgc_supervision_test`，且强制 `version_code` 含 `test`）：
  - 默认 dry-run 仅校验 `docs/04-baseline-data/standard_nodes_215_v20261130.json` 并输出规划摘要，不写库；
  - 取得用户当次明确授权后，须同时传入 `--execute --confirm wdgc_supervision_test` 写入临时测试基线 `v0.9-test-sa`（215 条显式全标 `SA` 并发布）；
  - 严禁将 `v0.9-test-sa` 等测试基线 dump/复制进生产，亦不得以此替代正式生产前 `G-01` 人工定标。

## 7. 未来生产初始化流程

以下步骤是唯一的生产初始化路径，当前均未执行。

### 7.1 前置确认

1. 用户明确批准本次生产初始化及允许创建的资源范围。
2. 确认生产部署拓扑、网络、备份、日志、秘密管理和回滚方案。
3. 独立准备生产配置与凭证，不复制开发测试配置。
4. 确认 `wdgc_supervision` 为全新空库；若名称已存在，必须停止并查明来源，不得直接覆盖。
5. 单独拍板生产 Redis 拓扑；若复用当前实例的 DB 1，必须先处理其中历史测试键并再次授权，推荐改用独立生产实例。
6. **确认 `G-01` 门禁材料就绪（`DEC-005 §五`，一票否决）**：正式生产基线（如 `v1.0-prod`）的 215 条标准节点 `min_duty_role`（`SA`/`SP`/`SZ`）已完成人工定标并取得项目负责人书面签认。

### 7.2 初始化顺序

1. 创建生产空 MySQL 逻辑库和生产专用应用账号，授予最小必要权限。
2. 从受控 Git 版本检出代码，执行 Alembic `upgrade head`，核对迁移 head 和模型漂移。
3. 通过版本化种子执行幂等初始化，核对系统角色、权限、菜单、参数和字典。
4. 通过生产管理端录入业务基线，或使用经过审核的来源导入流程，并完成 **`G-01` 签认版 215 条正式基线（含人工定标 `min_duty_role`）发布**；严禁从测试库复制 `v0.9-test-sa` 等临时基线。
5. 初始化生产 Redis。不得复制 DB 2 或其他测试编号中的键到生产。
6. 使用生产配置启动服务，验证 MySQL、Redis、认证、权限、审计、备份恢复和健康检查。
7. 小程序生产启用前，确认后端 C4 选项 A 防护已就绪（已随 `2a6fb39` 合入 `main`），并完成小程序前端 `wx-phone-login` `login_code` 传参适配与端到端联调回归。
8. 按上线门禁完成技术及第三方复核，未通过不得开放真实业务使用。

### 7.3 初始化失败处理

- 保留现场、日志和审计信息，先判断影响范围。
- 不得为了“重来一次”自动删库、删卷或清空 Redis。
- 任何清理和重新初始化必须重新取得明确授权。
- 配置回滚不得恢复已轮换的旧密码，也不得把秘密写入回滚提交。

## 8. 禁止事项

1. 禁止将开发测试数据库 dump 导入生产，或复制测试数据卷作为生产卷。
2. 禁止将 `.env.dev`、测试密码或整套测试配置复制到生产。
3. 禁止把生产指向 `wdgc_supervision_test` 或 Redis DB 2。
4. 禁止把当前含历史测试键的 Redis DB 1 直接视为生产就绪。
5. 禁止未经当次许可创建生产资源、删库、清库、重置或删除数据卷。
6. 禁止在 Git、Markdown、测试日志、问题反馈或聊天中写入明文凭证。
7. 禁止依赖 dev 自动迁移生成生产结构；生产结构以 Alembic 手写迁移为唯一事实来源。
8. 禁止借环境治理擅自修改业务表结构、未授权执行数据库清理，或手写破坏 B6 契约生成器的 PRD 第 6 章。

## 9. 验证清单

### 9.1 开发测试治理检查

- [ ] 后端有效 MySQL 配置为 `wdgc_supervision_test`。
- [ ] `wdgc_supervision` 不存在，且未作为生产空库预先创建。
- [ ] 后端有效 Redis 配置为 DB 2。
- [ ] 未清理、迁移或复制 DB 1 的历史键。
- [ ] compose 不含任何应用或 root 密码字面量（含健康检查），当前密码不出现在跟踪文件 diff 中。
- [ ] compose 可通过 `--env-file src/backend/env/.env.dev` 完成配置解析。
- [ ] MySQL、Redis 健康检查通过，且未发生未经授权的数据变更。

### 9.2 生产上线前检查

- [ ] 本次生产创建与初始化已获得明确授权。
- [ ] 生产配置、账号和凭证与开发测试完全独立。
- [ ] 生产 MySQL 为全新空库，迁移和系统种子核验通过。
- [ ] 业务基线仅来自管理端录入或审核来源导入。
- [ ] **`G-01`（`DEC-005 §五`，阻塞性上线门禁，一票否决）**：正式生产环境已录入并发布经项目负责人书面签认的 215 条人工定标正式基线（如 `v1.0-prod`，全部启用节点 `min_duty_role` 人工定标齐备，未混入测试库 `v0.9-test-sa`）。
- [ ] 生产 Redis 拓扑已拍板，历史测试键未进入生产。
- [ ] 未复制测试数据、测试配置或测试凭证。
- [ ] C4（含小程序前端 `login_code` 联调适配）、备份恢复、安全、权限、审计和第三方上线门禁通过。

## 10. 当前未完成事项

- 双环境配置结构设计文档已落盘（`docs/03-architecture/dual-environment-configuration-design.md`），但生产配置模板与生产配置实例尚未创建。
- 数据盘点脚本 `scripts/data_inventory.py` 已于 `2026-12-09`（`T-0012`）完成隔离测试库 `wdgc_supervision_test` 首次只读盘点（结果见 `docs/05-verification/test-db-data-inventory-2026-12-09.md`）；后续如将 `biz_project_node` / `biz_project_node_review` 纳入盘点或推进真实重置，须另行评审与授权。
- 测试库重置脚本 `scripts/reset_test_data.py` 已实现并适配 15 步外键删除顺序（默认 dry-run，仅虚构数据与 SQLite FK 测试验证），从未执行；实际执行须当次单独授权。
- 生产 Redis 是否采用独立实例尚未拍板，DB 1 历史测试键未清理。
- 生产 MySQL、生产配置、生产凭证和生产 Redis 均未创建。
- 当前业务表仍无 `data_origin` 等来源标记（如需引入须另行立项评审）。
- 小程序前端 `src/mp-app/src/api/module_system/auth.ts` 尚待随小程序联调补充 `login_code`（对应 C4 选项 A 后端要求）。
- **`G-01`（上线阻塞门禁）**：正式生产上线前须完成 215 条标准节点 `min_duty_role` 人工定标并经项目负责人书面签认，以正式生产基线（如 `v1.0-prod`）录入发布。

这些事项不得因本规范落盘而被描述为已经完成。

## 11. 关联文档

- `docs/development-environment-setup.md`：开发测试工具链、容器与项目级隔离要求。
- `src/backend/README.md`：当前本地配置、compose 启动命令和 MySQL/Redis 编号约定。
- `docs/03-architecture/ADR-001-tenant-identity-and-authorization.md`：身份权限与租户隔离基线。
- `docs/03-architecture/ADR-002-evidence-contract-and-node-library.md`：D1 新契约与 B1 节点库版本化基线。
- `docs/03-architecture/ADR-003-fastapiadmin-baseline-selection.md`：D2 FastapiAdmin 底座选型、早期设想作废说明与工程演进基线。
- `docs/05-verification/test-db-data-inventory-2026-12-09.md`：`wdgc_supervision_test` 首次只读聚合盘点实录（`T-0012`）。
- 协同仓 `baseline/decisions/DEC-001-项目基础决议与统一开发口径.md`：一期边界、两段式 PRD 和 B6 契约红线。
- 协同仓 `baseline/decisions/DEC-002-跨企业流转与唯一拥有者闭环规则.md`：身份流转与审计约束。
- 协同仓 `baseline/decisions/DEC-003-课题组1130源文口径采信与D1留存补充决议.md`：215 条源文口径采信与选项 B 留存决议。
- 协同仓 `baseline/decisions/DEC-004-D1新契约结构拍板与双00目录裁决.md`：D1 六项结构决策与双 00 目录裁决。
- 协同仓 `baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md`：一期履职留痕总定调与 §五 `G-01` 正式上线强门禁。
