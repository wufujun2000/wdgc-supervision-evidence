# 开发测试与生产数据库隔离治理（`chore/test-database-rename`）第三方独立评审报告（2026-12-02）

| 项目 | 内容 |
| :--- | :--- |
| 评审对象 | 工程仓远端分支 `origin/chore/test-database-rename`（HEAD **`9b5cdaa`**，相对已合入 `main` 的 `2a6fb39` 共变更 **11 个文件、`+3068 / -8` 行**，含 `e47f050`、`efc8fec`、`9b5cdaa`）及协同仓提请同步（[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)，`02fd186`） |
| 评审依据 | 协同仓 `DEC-001`~`DEC-004`、工程仓 `ADR-001` / `ADR-002`（Alembic 单头 `d0e1f2a3b4c5`）、`2a6fb39` 全部 48 张 ORM 模型表与 10 份 Alembic 迁移约束、`src/backend/app/config/setting.py`、`docs/development-environment-setup.md` |
| 评审方式与透明边界 | 本机无 Docker 与 `fastapi` 完整运行环境，未连接真实 MySQL/Redis。本次第三方独立复审严格执行：<br>1. `git diff origin/main..origin/chore/test-database-rename` 全部 11 个变更文件逐行走查；<br>2. AST 自动对账 `setting.py` 全部 **108 项 `Settings` 字段** 与 `dual-environment-configuration-design.md`；<br>3. 全仓 48 个模型类与 10 份 Alembic 迁移的外键（FK）及 `is_deleted` 列全量交叉核查；<br>4. 在隔离临时归档目录（`9b5cdaa`）实际执行 `pytest -v --noconftest test_data_inventory.py test_reset_test_data.py`（**73 passed / 2 failed**：2 项仅因本机缺少 `fastapi` 无法导入 `app/__init__.py`，与脚本逻辑无关）；<br>5. 依据真实 Alembic/模型外键在隔离 SQLite（开启 `PRAGMA foreign_keys=ON`）对 `reset_test_data.py` 做 **4 类 `is_deleted=1` 场景实测复现**，并对 11 份 `src/backend/sql/*.json` 种子做实跑装载核对，以及实跑 CLI `--env prod` 缺 `--allow-production` 边界。技术侧提请中申报的 Ruff、`docker compose config --quiet` 与 75 项全通过结果按自报归档。 |
| 负责人拍板（2026-12-02） | 1. **工程仓合并门禁**：采纳第三方裁定 **`Request Changes（暂缓合并 main）`**，要求技术修复 **`R-C1`、`R-C2`**（并建议同批收口 **`R-M1~R-M3`**），经第三方快速复验后再合入 `main`；<br>2. **`deploy/dev/docker-compose.yml` 第 9 行 `MYSQL_ROOT_PASSWORD` 口径（对应 `R-C2`）**：**选项 A**——一并改为环境变量引用（`${MYSQL_ROOT_PASSWORD:?...}`），跟踪文件彻底零密码字面量，与 `dual-environment-configuration-design.md` §9.3 完全一致。 |
| **裁定结论** | **`Request Changes（暂缓合并 main）`—— 存在 2 项阻塞级缺陷（`R-C1` P0、`R-C2` P1），另列 3 项建议同批收口改进项（`R-M1~R-M3`）** |

---

## 一、已核验肯定成果（主体框架与红线纪律良好）

1. **治理边界与红线清晰**：明确区分「已落地开发测试治理」与「尚未创建的生产环境」，未越权创建生产库/生产配置/生产凭证，未对真实库执行盘点或重置，也未擅自修改 `src/backend/app/` 业务代码、`vendor/`、`AGENTS.md` 或 `.env*` 真实密钥。
2. **双环境配置矩阵 100% 对齐 `Settings`**：经 Python AST 自动化比对 `9b5cdaa` 的 `docs/03-architecture/dual-environment-configuration-design.md` 与 [`src/backend/app/config/setting.py`](../../src/backend/app/config/setting.py)，**108 项 `Settings` 字段全部覆盖、零漏项、零拼写差异**（含 `T-04` 双端会话基线、IP 限流、5 错锁 15 分钟与 `C4` 微信配置）。
3. **跨仓口径准确对接**：`docs/03-architecture/environment-isolation-and-production-initialization.md` 准确对齐 `DEC-001~004`、`ADR-001/002`（Alembic 单头 `d0e1f2a3b4c5`）、`C4` 选项 A＋小程序前端 `login_code` 上线前联调门禁，严守“测试数据/配置不晋升、生产从空库起步、不将含历史测试键的 Redis DB 1 直接视作生产就绪”。
4. **盘点与重置脚本安全基底扎实**：
   - `scripts/data_inventory.py` 默认只读、`SET SESSION TRANSACTION READ ONLY`、仅聚合计数不输出明文与行级 ID、`sys_user_wx_binding` 不读 `openid/unionid`、已同步覆盖 B1 节点库 4 表与 Track A 微信绑定表；实跑 `load_seed_tables` 正确展开全部 11 份 `src/backend/sql/*.json` 种子（含 `sys_menu` 187 条递归展开与 `sys_user_roles` 自然键解析）。
   - `scripts/reset_test_data.py` 默认 dry-run、拒连 `prod`/非 `wdgc_supervision_test`、实际删除强制 `--execute --confirm wdgc_supervision_test` 精确匹配、不碰 Redis、不删 `plat_owner_transfer_audit` / `plat_identity_audit` append-only 审计表、错误信息过滤密码与连接串。

---

## 二、合并门禁阻塞项（Blocker `R-C1~R-C2`，合并 `main` 前必须修复）

| 编号 | 级别 | 定位与实证证据（`9b5cdaa`） | 影响分析 | 必改修复与复验要求 |
| :---: | :---: | :--- | :--- | :--- |
| **`R-C1`** | **P0** | ① `scripts/reset_test_data.py:439-447`（`_fetch_dataset` 对 `soft_delete=True` 表附加 `WHERE is_deleted = 0`）<br>② `scripts/reset_test_data.py:279-308`（`apply_deletes` 执行物理 `DELETE FROM ...`）<br>③ `src/backend/tests/test_reset_test_data.py:674`（SQLite FK 测试自己手写无 `WHERE is_deleted = 0` 的 `SELECT`，绕过了真实 `_fetch_dataset` 且未构造 `is_deleted=1` 测试行） | **只读未软删行，却做物理硬删除：导致测试库重置遇软删行必撞崩外键，且会击穿冲突守卫静默误删非测试企业历史记录**。<br>依据 `2a6fb39` 真实外键定义在隔离 SQLite（`PRAGMA foreign_keys=ON`）4 类场景实测 **4/4 稳定复现**：<br>1. **测试企业含 `is_deleted=1` 子行（如已软删 `biz_project`）**：脚本漏读子行，删父表 `plat_enterprise` 时直接 `IntegrityError: FOREIGN KEY constraint failed`（MySQL `1451`）回滚失败；<br>2. **非测试企业含 `is_deleted=1` 的 `biz_tenant_member` 引用测试命名 `sys_user`**：脚本漏读该引用 → `conflict_user_count=0`（守卫击穿）→ `DELETE FROM sys_user` 经 `ON DELETE CASCADE` **将非测试企业历史软删成员行静默连根物理删除**（实测剩余行 `1 → 0`）；<br>3. **非测试企业含 `is_deleted=1` 的 `biz_project_baseline_lock` / `biz_tenant_node_ext` 引用测试命名基线版本**：守卫击穿（`conflict_baseline_version_count=0`），删 `plat_node_baseline_version` 撞 `ON DELETE RESTRICT` 崩溃；<br>4. **非测试企业 `biz_project_member` 引用上述软删 `biz_tenant_member`**：删 `sys_user` 级联触发 `ON DELETE RESTRICT` 崩溃。 | 1. **`reset_test_data.py` 的 `_fetch_dataset` 既然执行物理删除，必须读取全部物理行**（移除 `WHERE is_deleted = 0` 过滤），使冲突守卫与 15 步子→父删除均基于真实物理引用关系执行（含已被软删除的测试企业/用户/基线版本及其物理子行），并在 `REPORT_NOTES` 与输出中显式注明“重置脚本按物理行〔含 `is_deleted=1`〕计划与计数，与 `data_inventory.py` 有效行统计口径不同”；<br>2. **`test_reset_test_data.py` 必须改走真实 `_fetch_dataset`（或通过 `run_reset`）**，并在 `PRAGMA foreign_keys=ON` 下补齐上述 4 类 `is_deleted=1` 场景的回归测试。 |
| **`R-C2`** | **P1** | ① `deploy/dev/docker-compose.yml:20`<br>`test: ["CMD", "mysqladmin", "ping", "-h", "localhost", "-uwdgc_app", "-pwdgc_app_dev"]`<br>② `deploy/dev/docker-compose.yml:9`<br>`MYSQL_ROOT_PASSWORD: wdgc_root_dev` | **旧明文密码仍在跟踪文件中残留，且 MySQL 健康检查处于“密码报错但退出码为 0”的假绿状态**：<br>1. `docker-compose.yml:12` 已将 `MYSQL_PASSWORD` 改为 `${DATABASE_PASSWORD:?...}`，但第 20 行健康检查仍硬编码旧应用密码 `-pwdgc_app_dev`；且 MySQL 8.0 `mysqladmin ping` 在 daemon 存活时即便因密码错报 `Access denied` 仍返回退出码 `0`，掩盖了已轮换应用密码后的健康检查认证失败；<br>2. 第 9 行亦硬编码 `MYSQL_ROOT_PASSWORD: wdgc_root_dev`；两处均与同分支 `dual-environment-configuration-design.md:253-259`（§9.3“发现秘密时先停止提交，不以‘开发密码’作为可提交理由”）直接矛盾。 | **依项目负责人 2026-12-02 拍板选项 A**：<br>1. 第 20 行健康检查删除 `-pwdgc_app_dev`：仅探活直接用 `["CMD", "mysqladmin", "ping", "-h", "127.0.0.1", "--silent"]`（不传密码）；若需真校验应用账密可用，改用 `CMD-SHELL` 在容器内通过 `MYSQL_PWD` 执行 `mysql -e "SELECT 1"`；<br>2. 第 9 行 `MYSQL_ROOT_PASSWORD` 一并改为 `${MYSQL_ROOT_PASSWORD:?Set MYSQL_ROOT_PASSWORD in src/backend/env/.env.dev}`（同步在配套文档说明本地 `.env.dev` 补充该变量）；<br>3. 全仓跟踪文件 `git grep` 核查确保零残留 `wdgc_app_dev` / `wdgc_root_dev`，并同步跑通 `docker compose --env-file src/backend/env/.env.dev -f deploy/dev/docker-compose.yml config --quiet`。 |

---

## 三、建议同批收口项（中低风险 `R-M1~R-M3`）

| 编号 | 级别 | 定位与实证证据（`9b5cdaa`） | 建议改法 |
| :---: | :---: | :--- | :--- |
| **`R-M1`** | 中 | `scripts/data_inventory.py:689-693`（`main()` 先执行 `_load_backend()` 后调用 `ensure_target_allowed`） | **生产缺失确认标记未做到“连接/加载前拒绝”**：本机隔离归档实跑 `python scripts/data_inventory.py --env prod`（未传 `--allow-production`）时，脚本先加载后端并尝试读取 `.env.prod`（还触发 `app/core/database.py` 模块级建引擎），最终输出的是 `无法加载后端配置(ModuleNotFoundError)` 而非明确的“生产盘点必须显式传入 `--allow-production`”。建议仿照 `reset_test_data.py` 的 `ensure_reset_invocation`，在 `_load_backend()` **之前**先校验 `env == "prod"` 时必带 `--allow-production`。 |
| **`R-M2`** | 中 | `scripts/data_inventory.py:694`<br>`scripts/reset_test_data.py:518`<br>`src/backend/app/core/database.py:26` | **关闭脚本侧 `DATABASE_ECHO` 防 ID 泄漏与破坏 JSON 输出**：两支脚本复用 `database.py` 的 `create_sync_engine()` 时默认继承 `echo=settings.DATABASE_ECHO`。当开发者本地 `.env.dev` 开启 `DATABASE_ECHO=True` 时，SQLAlchemy 会把 `DELETE ... WHERE id IN (...)` 的主键 ID 与 SQL 语句打印到 stdout，既违背“不输出行 ID”的安全约定，又会污染 `--format json` 机器输出。建议脚本侧显式 `create_engine(settings.DB_URI, echo=False, pool_pre_ping=True, pool_recycle=settings.POOL_RECYCLE)`（还可避免导入 `database.py` 时顺带在模块级初始化无用的 `async_engine`）。 |
| **`R-M3`** | 低 | `docs/03-architecture/environment-isolation-and-production-initialization.md`<br>`docs/development-environment-setup.md` | **存量旧 Docker 数据卷初始化行为防坑提示**：`mysql:8.0` 官方镜像的 `MYSQL_DATABASE`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_ROOT_PASSWORD` 环境变量**仅在 `wdgc-mysql-data` 首次为空卷初始化时生效**。建议在文档中补注一句：已有旧卷的开发者仅修改 compose 与 `.env.dev` 不会自动创建 `wdgc_supervision_test` 或修改容器内用户密码，需对已存卷按既有账号显式执行建库与 `ALTER USER`（不提倡直接删卷以免误毁存量数据）。 |

---

## 四、快速复验门禁（放行条件）

技术团队在 `chore/test-database-rename` 完成以下动作后，提请第三方快速复验，通过即放行合并 `main`：

1. 修复 **`R-C1`**（`_fetch_dataset` 去 `WHERE is_deleted = 0`、口径注释更新、补 4 类 `is_deleted=1` 走真实取数路径的 `PRAGMA foreign_keys=ON` 测试）；
2. 按**选项 A** 修复 **`R-C2`**（`deploy/dev/docker-compose.yml` 第 20 行去 `-pwdgc_app_dev`、第 9 行改 `${MYSQL_ROOT_PASSWORD:?...}`、配套文档更新、`git grep` 清零明文密码字面量）；
3. 建议同批收口 **`R-M1~R-M3`**；
4. 补跑 Ruff、`test_data_inventory.py`＋`test_reset_test_data.py`（全绿）以及 `docker compose --env-file src/backend/env/.env.dev -f deploy/dev/docker-compose.yml config --quiet`。
