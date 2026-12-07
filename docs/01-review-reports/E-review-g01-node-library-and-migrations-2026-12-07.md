# `DEC-005 §五`（门禁 `G-01`）平台节点库配套、测试基线脚本与迁移对齐独立复核报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0008`**（`P1-本周必做`） |
| 复核对象 | 工程仓 `origin/main`（当前 HEAD **`89f5ef6`**），重点覆盖 2026-12-05 ~ 2026-12-06 合入的 4 笔技术提交：<br>1. `b189484`：`[技术] 落实 DEC-005 §五（门禁 G-01）：补齐平台节点库复制与批量定标、测试基线脚本与上线核验清单`（14 文件）<br>2. `b11e242`：`[技术] 补充测试基线防忘指引、空态提示并刷新交接水位`（3 文件，按视角隔离规则未读取 `docs/99-session-handoff/tech/CURRENT.md`）<br>3. `ed42a39`：`[技术] 对齐平台端标准布局重构标准节点库页面（FaWorkbench + 单行可展开 FaSearchBar）`（2 文件）<br>4. `a071992`：`[技术] 对齐模型与数据库 4 处列元信息并消除 dev 启动自动迁移误报`（2 文件） |
| 复核依据 | ① 协同仓最高准绳 [`DEC-005 §五`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md#L107-L112)（`029fe33`）；<br>② 协同仓 [`RULE-01 v1.2`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) 与 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)；<br>③ 前序放行报告 [`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](./E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)（`4ef4d93`） |
| 复核方式与透明边界 | 全程严格只读，未修改任何正式代码、配置或协同仓正式业务/需求文件；在被 `.gitignore` 忽略的 `tmp/.venv` 隔离环境（预编译二进制 wheel）中完成：<br>1. 逐行审查 2 个新 Alembic 迁移（`f2a3b4c5d6e7`、`a3b4c5d6e7f8`）、`platform/node_library/` 后端全栈、`scripts/seed_test_baseline_v09.py`、`sys_menu.json`、`platform-web` 标准节点库页面及单测；<br>2. 本地实跑 `alembic heads` 与 `history`、B6 契约 `--check`、`seed_test_baseline_v09.py --env dev` dry-run、Ruff `--no-fix` 静态检查，以及 **8 组后端与迁移回归测试（`70 passed, 0 failed, 0 skipped` in 80.03s，SQLite + Mock Redis）**，验证后已立即 `rm -rf tmp/.venv` 清理现场；<br>3. 如实标注未覆盖边界：本机无运行中 MySQL 8.0 / Redis 服务，未实跑 MySQL DDL / `test_node_library_mysql.py`；本机未安装 `src/platform-web/node_modules`，前端为源码直审，未实跑 `vitest` / `vue-tsc` / `vite build`。 |
| **裁定结论** | **`Approve with Minor Comments` —— 0 Blocker / 3 项中优建议（P1）/ 2 组低优建议（P2）**<br>无阻塞项。已同步刷新协同仓 `STATUS.md`，并在飞书 `T-0008` 回填路径与 Commit Hash 后转回项目负责人确认回复与关单。 |

---

## 一、四大核心红线核验结论（全部 PASS）

| 核验维度 | 核验结论 | 实证依据与代码核查明细 |
| :--- | :---: | :--- |
| **1. Alembic 迁移单头与结构对齐**<br>（`f2a3b4c5d6e7`、`a3b4c5d6e7f8`） | **PASS** | • **单头迁移链完整**：实跑 `alembic heads` 输出单头 `a3b4c5d6e7f8 (head)`；历史链 `e1f2a3b4c5d6 -> f2a3b4c5d6e7 -> a3b4c5d6e7f8` 连续无分叉。<br>• **双轨菜单迁移 `f2a3b4c5d6e7`**：[`2026_12_05_2100_f2a3b4c5d6e7.py`](../../src/backend/app/alembic/versions/2026_12_05_2100_f2a3b4c5d6e7.py) 与 [`sys_menu.json`](../../src/backend/sql/sys_menu.json#L4472-L4493) 双轨完全同源（`PlatformNodeLibrary` 菜单 + 3 个按钮权限）；使用确定性 `uuid5(NAMESPACE_URL, "wdgc:sys_menu:<key>")` 防撞并显式冲突拦截；`upgrade()` 按 `route_name="Platform"` 检索父目录（由前序 `d4e5f6a7b8c9` 在存量库保障存在）；`downgrade()` 精确按 `permission/route_name + uuid` 删除，且 `sys_role_menus.menu_id` 外键带 `ondelete="CASCADE"` 保障可安全回滚；`test_node_library_api.py::TestNodeLibraryMenuDualTrack` 实测幂等与往返通过。<br>• **列元信息对齐 `a3b4c5d6e7f8` 与模型修复**：[`2026_12_05_2358_a3b4c5d6e7f8.py`](../../src/backend/app/alembic/versions/2026_12_05_2358_a3b4c5d6e7f8.py) 对齐 `biz_project.status`、`plat_identity_audit.event_type`、`sys_user.mobile` 3 处列注释；已核对原建表迁移（`e5f6a7b8c9d0.py:161`、`a7b8c9d0e1f2.py:123`）及 `sys_user.mobile`（`user/model.py:78`）均无 `server_default`，MySQL `MODIFY COLUMN` 不会误清列默认值，且 SQLite 路径显式安全跳过；[`system/user/model.py:92`](../../src/backend/app/modules/system/user/model.py#L92) 的 `pwd_must_change` 改用 `SqlalchemyUtil.get_boolean_server_default(settings.DATABASE_TYPE, False)`（MySQL/SQLite 返回 `text("0")`），消除了与反射结果 `'0'` 的假性漂移。 |
| **2. `min_duty_role` `409` 强门禁未松动**<br>（`DEC-005 §五` 核心底线） | **PASS** | • **模型与导入零兜底**：[`PlatStandardNodeModel.min_duty_role`](../../src/backend/app/modules/platform/node_library/model.py#L56-L58) 维持 `nullable=True, default=None`；[`load_standard_nodes_json`](../../src/backend/app/modules/platform/node_library/service.py#L59) 原样读取 `raw.get("min_duty_role")`（对 215 JSON 全为 `None`）；[`clone_version_to_draft`](../../src/backend/app/modules/platform/node_library/service.py#L353) 原样复制 `src.min_duty_role`，未标注行绝不静默填 `SA`。<br>• **实例化 `409` 强拒保持不变**：[`ProjectNodeService.create_project_node`](../../src/backend/app/modules/tenant/project_node/service.py#L220-L225) 仍对 `not min_duty_role` 返回 `409 NODE_DUTY_ROLE_UNLABELED`；`test_seed_test_baseline_v09.py::test_v09_test_sa_unlocks_sa_while_strict_gate_remains` 实测 `v0.9-test-sa` 正常实例化、`None` 样本仍 `409`、`SP` 样本对 `SA` 成员仍 `403`。<br>• **草稿态/锁版与批量原子性**：仅已发布版（`status == 1`）可复制为新草稿；单条/批量更新经 `_require_draft` 加 `FOR UPDATE` 行锁拦截已发布/归档态（`409`）；`batch_update_duty_role` 先核对全部 `node_codes` 存在性，缺一即整批 `404` 拒绝。 |
| **3. `seed_test_baseline_v09.py` fail-closed 防误入生产** | **PASS** | [`scripts/seed_test_baseline_v09.py`](../../scripts/seed_test_baseline_v09.py) 落实 5 层防呆守卫：<br>1. `--env` 仅允许 `dev`，`prod`/`staging` 均拒绝；<br>2. `--version-code` 强制包含 `"test"`（大小写不敏感），显式拒绝如 `v1.0-prod`；<br>3. 默认 `dry-run`（只读校验 215 JSON 并输出计划摘要，不加载数据库引擎）；<br>4. `--execute` 必须同时传入精确匹配的 `--confirm wdgc_supervision_test`；<br>5. 连库前校验 `DATABASE_TYPE == "mysql"` 且 `DATABASE_NAME == "wdgc_supervision_test"`，入库前执行 `SELECT DATABASE()` 二次核对；单事务幂等（已存在返回 `already_exists` 不覆写），异常输出脱敏不泄密。测试 `test_seed_test_baseline_v09.py`（5/5 passed）与架构文档 [`environment-isolation-and-production-initialization.md`](../03-architecture/environment-isolation-and-production-initialization.md) 已同步登记 `G-01` 门禁。 |
| **4. 权限边界与前端标准布局重构** | **PASS** | • **后端路由权限与上下文隔离**：[`node_library/controller.py`](../../src/backend/app/modules/platform/node_library/controller.py) 注册于 `/api/v1/platform/node-library`，全部 7 个端点均绑定对应 `AuthPermission`（`query`/`create`/`update`/`publish`）、使用 `OperationLogRoute` 记审计、并在控制器外层包 `cleared_tenant_context()`；`test_node_library_api.py` 实测验证未授权普通用户 `403` 拒绝、获授权 `SYSADMIN` 可正常查询与建草稿。<br>• **前端页面与交互安全性**：[`nodeLibrary.ts`](../../src/platform-web/src/api/module_platform/nodeLibrary.ts) 与 [`node_library/index.vue`](../../src/platform-web/src/views/module_platform/node_library/index.vue) 完成 `FaWorkbench + FaSidePanel + FaSearchBar + FaTableHeader` 标准布局对齐（`props` 与公共容器/搜索栏组件匹配）；内置 `nodesRequestSeq` 请求序号防快速切换版本时慢响应覆盖当前列表；多选勾选框与批量提交逻辑对已发布版本显式锁定只读，并与按钮权限 `checkPerm` 对齐。 |

---

## 二、非阻塞随行改进建议（0 Blocker / 3 P1 / 2 组 P2）

### 2.1 中优建议（P1，共 3 项，建议并入 `T-0009` 或下一工程轮顺手补齐）

1. **`M-01` 平台/租户域双向隔离纵深加固**
   - **定位**：[`src/backend/app/modules/platform/node_library/controller.py`](../../src/backend/app/modules/platform/node_library/controller.py)（全 7 个端点）及 [`src/backend/app/modules/system/user/service.py:339-350`](../../src/backend/app/modules/system/user/service.py#L339-L350)（`_set_user_roles`）。
   - **现状与隐患**：现有 `B-04` 仅单向阻止平台账号（含持有 `module_platform:*` 菜单角色者）绑入企业成员；但反向路径（`UserService._set_user_roles`）未拦截给在职租户成员（`biz_tenant_member.status = 0`）分配平台角色（如 `SYSADMIN` 或含 `module_platform:*` 权限的角色），且 `node_library/controller.py` 未像 `dependencies.py` 之外的服务层再核查 `auth.user.tenant_id is None`。虽然当前租户管理员无权调用 `/system/user/*` 自授系统角色，不构成现网可利用提权，但为防止平台运维误操作导致双域混同，建议在 `_set_user_roles` 与平台节点库接口补充双向域隔离校验。

2. **`M-02` `seed_test_baseline_v09.py` 显式锁定 `ENVIRONMENT` 环境变量**
   - **定位**：[`scripts/seed_test_baseline_v09.py:284`](../../scripts/seed_test_baseline_v09.py#L284)。
   - **现状与风险**：`main()` 在调用 `inv._load_backend()` 前未像 [`scripts/data_inventory.py:708`](../../scripts/data_inventory.py#L708) 那样设置 `os.environ["ENVIRONMENT"] = args.env`。若执行者 shell 进程已设置 `ENVIRONMENT=prod`，`settings` 会误加载 `.env.prod`（尽管后续 `ensure_seed_allowed` 会因 `DATABASE_NAME != "wdgc_supervision_test"` 拒连生产库，不会误写，但属于不必要配置读取且报错指向不明）。建议在 `inv._load_backend()` 前补充 `os.environ["ENVIRONMENT"] = args.env`。

3. **`M-03` 生产前端版本空态文案去除测试脚本指令与库名暴露**
   - **定位**：[`src/platform-web/src/views/module_platform/node_library/index.vue:22-29`](../../src/platform-web/src/views/module_platform/node_library/index.vue#L22-L29)。
   - **现状与风险**：当基线版本列表为空时，界面直接渲染完整命令行 `scripts/seed_test_baseline_v09.py --env dev --execute --confirm wdgc_supervision_test` 及测试库名 `wdgc_supervision_test`。生产空库首次上线录库前打开该页面亦会看到测试脚本与测试库名提示。建议通过 `import.meta.env.DEV` 条件渲染 dev 初始化指令，生产构建仅保留“请按上线门禁 `G-01` 录入经项目负责人签认的正式基线版本”引导文案。

### 2.2 低优建议（P2，共 2 组）

4. **`L-01` 文档/注释与归档状态显示微瑕**
   - [`docs/03-architecture/environment-isolation-and-production-initialization.md:9`](../03-architecture/environment-isolation-and-production-initialization.md#L9) 元数据仍写 `Alembic 单头 f2a3b4c5d6e7`，未随 `a071992` 更新为 `a3b4c5d6e7f8`；
   - [`scripts/data_inventory.py:13`](../../scripts/data_inventory.py#L13) 与 [第 86 行](../../scripts/data_inventory.py#L86) 双轨菜单迁移口径注释仍只列 `d4e5f6a7b8c9 / f6a7b8c9d0e1`，可顺手补注 `f2a3b4c5d6e7`；
   - [`node_library/index.vue:119`](../../src/platform-web/src/views/module_platform/node_library/index.vue#L119) 右侧标题栏状态标签仅区分 `isDraft ? '草稿可编辑' : '已发布只读'`，对 `status === 2`（已归档）显示为“已发布只读”（左侧栏第 42 行已正确显示“已归档”）。

5. **`L-02` 测试脚本软删冲突与关键字 `ilike` 转义细节**
   - [`scripts/seed_test_baseline_v09.py:145-161`](../../scripts/seed_test_baseline_v09.py#L145-L161) 幂等查重过滤了 `is_deleted.is_(False)`，若版本表存在同 `version_code` 的软删行，后续插入会触发唯一键冲突（非安全问题，建议查重时同步检测或显式报错提示）；此外 `already_exists` 分支固定返回 `"min_duty_role": "SA"` 未读取库内实际分布；
   - [`platform/node_library/service.py:404`](../../src/backend/app/modules/platform/node_library/service.py#L404) `keyword` 模糊匹配未转义 `%` / `_`（只读查询，输入 `%` 仅等同于通配全表）。

---

## 三、本地独立实跑实录 vs 待外部环境复验边界

| 验证项 | 验证主体与环境 | 实测结果与客观边界 |
| :--- | :--- | :--- |
| **Alembic 单头与迁移历史** | **专家本地实跑**（`tmp/.venv`） | `alembic heads` 返回 **`a3b4c5d6e7f8 (head)`**；`alembic history -r e1f2a3b4c5d6:head` 确认单链 `e1f2a3b4c5d6 -> f2a3b4c5d6e7 -> a3b4c5d6e7f8`。 |
| **B6 契约零漂移校验** | **专家本地实跑**（`tmp/.venv`） | `python scripts/generate_prd_ch6_contract.py --check` 退出码 `0`（`生成物与 SSOT 一致`）。 |
| **测试基线脚本 dry-run** | **专家本地实跑**（`tmp/.venv`） | `python scripts/seed_test_baseline_v09.py --env dev` 退出码 `0`，输出 `status="dry_run"`, `read_only=true`, `planned_node_count=215`, `v_count=14`, `p_count=201`, `explicit_min_duty_role="SA"`。 |
| **Ruff 只读静态检查** | **专家本地实跑**（`tmp/.venv`，`--no-fix`，`cwd=src/backend`） | 对 `scripts/seed_test_baseline_v09.py`、`app/modules/platform/node_library/`、`2026_12_05_2100_f2a3b4c5d6e7.py`、`2026_12_05_2358_a3b4c5d6e7f8.py`、`app/modules/system/user/model.py`、`tests/test_node_library_api.py`、`tests/test_seed_test_baseline_v09.py`、`tests/test_data_inventory.py` 实跑输出 **`All checks passed!`**（注：若在仓库根目录直接传 `--config src/backend/pyproject.toml` 运行，因 `app`/`evidence_contract` 未被识别为 first-party 会触发 8 处 `I001` 导入排序提示；在 `src/backend` 下执行完全通过）。 |
| **后端与迁移核心回归（8 组套件）** | **专家本地实跑**（`tmp/.venv`，SQLite + Mock Redis） | **`70 passed, 4 warnings in 80.03s`（0 failed, 0 skipped）**：`test_node_library_api.py`（3）、`test_seed_test_baseline_v09.py`（5）、`test_node_library_slice.py`（10）、`test_data_inventory.py`（38）、`test_migrations.py`（1，验证自举与 metadata 零漂移且无临时迁移残留）、`test_tenant_menu_migration.py`（2）、`test_stage1_security_hardening.py`（6）、`test_stage2_dec005_readiness.py`（5）。 |
| **真实 MySQL 8.0 DDL 与并发回归** | **待 MySQL 环境复验** | 本机无运行中 MySQL/Redis 服务，未实跑真实 MySQL 8.0 上的 `f2a3b4c5d6e7` / `a3b4c5d6e7f8` `upgrade/downgrade`、`dev` 启动自动迁移零差异校验及 `test_node_library_mysql.py`（已代码核查 `a3b4c5d6e7f8` 3 处 `alter_column` 与前序建表迁移均无 `server_default`，无误抹默认值风险）。 |
| **前端单测与构建** | **源码直审（未本地实跑）** | 本机未安装 `src/platform-web/node_modules`，未重跑 `vitest`、`vue-tsc --noEmit` 与 `vite build`；已逐行核对 `nodeLibrary.ts`、`node_library/index.vue`、`FaWorkbench`/`FaSidePanel`/`FaSearchBar` 组件契约及 `node-library.spec.ts` 测试断言逻辑。 |
