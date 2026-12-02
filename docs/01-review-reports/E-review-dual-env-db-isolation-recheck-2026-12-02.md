# 开发测试与生产数据库隔离治理（`chore/test-database-rename`）第三方快速复验报告（`R-C1~R-C2` / `R-M1~R-M3` 合并门禁 · 2026-12-02）

| 项目 | 内容 |
| :--- | :--- |
| 复验对象 | 工程仓分支 `origin/chore/test-database-rename` 修复提交 **`7ef3c47`**（`[技术] 修复配置治理复审阻塞项 R-C1/R-C2 及收口 R-M1~R-M3`；相对初审提交 `9b5cdaa` 变更 **9 个文件、`+285 / -65` 行**；相对分叉基线 `2a6fb39` 共 **11 个文件**） |
| 复验依据 | ① [`E-review-dual-env-db-isolation-2026-12-02.md`](./E-review-dual-env-db-isolation-2026-12-02.md)（`9ea7220`，阻塞项 `R-C1`、`R-C2` 及建议项 `R-M1~R-M3`）；<br>② 项目负责人 2026-12-02 拍板口径：`R-C2` 采用**选项 A**——`deploy/dev/docker-compose.yml` 第 9 行 `MYSQL_ROOT_PASSWORD` 一并改为环境变量引用，跟踪文件彻底零密码字面量；<br>③ 协同仓看板提请同步（[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)，`3521099`） |
| 复验方式与透明边界 | 本机无 Docker 与 `fastapi` 完整运行环境，未连接真实 MySQL/Redis。本次第三方快速复验严格执行：<br>1. `git diff 9b5cdaa..7ef3c47` 全部 9 个改动文件逐行走查；<br>2. 隔离归档目录（`7ef3c47`）实跑 `pytest -q --noconftest test_data_inventory.py test_reset_test_data.py`（79 项中 **76 passed**，3 项仅因缺 `fastapi` 报 `ModuleNotFoundError: No module named 'fastapi'`）；<br>3. 直接调用 `7ef3c47` 真实 `_fetch_dataset`＋`build_reset_plan`＋`apply_deletes` 在隔离 SQLite（开启 `PRAGMA foreign_keys=ON`）对 **4 类 `is_deleted=1` 对抗场景实测复跑**（**4/4 无错通过且零误删**）；<br>4. 子进程实跑 `scripts/data_inventory.py --env prod` 前置拒绝边界、Python `yaml.safe_load` 解析 `deploy/dev/docker-compose.yml`、全仓 `git grep` 密码字面量清零扫描与红线/合并冲突核验。技术侧在 `.venv` 中申报的 Ruff `--no-fix`、79/79 单测全绿与 `docker compose config --quiet` 按自报归档。 |
| **裁定结论** | **`Approve（快速复验通过）—— 0 Blocker / 0 Major；正式放行 `chore/test-database-rename`（`7ef3c47`）合并 `main`** |

---

## 一、阻塞项 `R-C1~R-C2` 逐项复验（2/2 PASS）

| 编号 | 复验结论 | 核验代码与实证证据（`origin/chore/test-database-rename` · `7ef3c47`） |
| :---: | :---: | :--- |
| **`R-C1`**<br>软删除行撞崩外键＋击穿非测试租户冲突守卫 | **PASS** | • **代码修复**：`scripts/reset_test_data.py` [`_fetch_dataset`](../../scripts/reset_test_data.py)（`L445-458`）已彻底移除 `WHERE is_deleted = 0`，新增 `_list_existing_tables`（`L425-442`，MySQL/FakeConn 查 `information_schema`，SQLite 测试兼容查 `sqlite_master`），使物理 `DELETE`、外键引用与冲突守卫全量基于真实物理行（含 `is_deleted=1`）；脚本 docstring（`L18-20`）、`REPORT_NOTES`（`L124`）及 `render_table`（`L372`）均显式注明“按全量物理行（含 `is_deleted=1`）计数，与 `data_inventory.py` 有效行统计口径不同”。<br>• **测试升级**：`src/backend/tests/test_reset_test_data.py` 将原 `test_apply_deletes_real_sqlite_foreign_keys_on`（`L641`）改走真实 `ri._fetch_dataset`，并新增 `test_fetch_dataset_reads_physical_rows_without_is_deleted_filter`（`L628`）与 `test_soft_deleted_rows_real_sqlite_fk_and_guards`（`L726`）。<br>• **本机对抗复跑实证**：在隔离 SQLite（`PRAGMA foreign_keys=ON`）同时构造并执行初审复现崩溃/误删的全部 4 类 `is_deleted=1` 场景，**4/4 无报错且零连带误删**：测试企业及其 `is_deleted=1` 子项目被干净物理清理；非测试企业及其软删成员行（`id=22, 23`）、软删基线锁（`id=121`）、软删扩展（`id=131`）与被引用测试命名账号/基线版本 100% 完好保留（`conflicts: users=2, versions=2`）。 |
| **`R-C2`**<br>明文密码清零＋消除健康检查假绿（按**选项 A**） | **PASS** | • **Compose 修复**（`deploy/dev/docker-compose.yml` 经 `yaml.safe_load` 解析合法）：<br>  - 第 9 行已改为 `MYSQL_ROOT_PASSWORD: "${MYSQL_ROOT_PASSWORD:?Set MYSQL_ROOT_PASSWORD in src/backend/env/.env.dev}"`；<br>  - 第 20 行健康检查已清除 `-pwdgc_app_dev`，改为 `["CMD-SHELL", 'MYSQL_PWD="$$MYSQL_PASSWORD" mysql -h 127.0.0.1 -u"$$MYSQL_USER" --protocol=TCP -e "SELECT 1" >/dev/null']`（密码错误时真实返回非零退出码，消除 `mysqladmin ping` 假绿且不将密码暴露到命令行参数）。<br>• **后端兼容性核对**：[`src/backend/app/config/setting.py`](../../src/backend/app/config/setting.py#L20) 已确认配置 `extra="ignore"`，本地 `.env.dev` 补充 `MYSQL_ROOT_PASSWORD` 不影响后端 `Settings` 加载。<br>• **全仓清零与文档同步**：`git grep` 全仓跟踪文件检索 `wdgc_app_dev` 与 `wdgc_root_dev` **双双零命中**；`dual-environment-configuration-design.md`、`environment-isolation-and-production-initialization.md`、`docs/development-environment-setup.md`、`src/backend/README.md` 均已同步更新。 |

---

## 二、建议项 `R-M1~R-M3` 逐项复验（3/3 PASS）

| 编号 | 复验结论 | 核验代码与实证证据（`7ef3c47`） |
| :---: | :---: | :--- |
| **`R-M1`**<br>生产缺失确认前置拒绝 | **PASS** | `scripts/data_inventory.py` 新增 `ensure_inventory_invocation`（`L275`）并在 `main()` 调用 `_load_backend()` 之前先行执行（`L705`）。本机隔离归档子进程实跑 `python3 scripts/data_inventory.py --env prod` 返回退出码 **`2`**，直接输出 `错误: 生产盘点必须显式传入 --allow-production，已拒绝`（未加载 `.env.prod` 或后端引擎）；补齐 `test_main_prod_without_flag_fails_before_connect`（`L378`）与 `test_cli_prod_without_flag_fails_before_backend_subprocess`（`L389`）。 |
| **`R-M2`**<br>禁用 SQL `echo` 防 ID 泄漏/污染 JSON | **PASS** | `scripts/data_inventory.py` 新增 `build_script_sync_engine`（`L644`，显式配置 `echo=False, echo_pool=False`，`_load_backend` 不再导入 `app.core.database` 避免模块级初始化无用 `async_engine`），`reset_test_data.py` 通过 `inv._load_backend` 复用；新增 `test_build_script_sync_engine_forces_echo_false`（`L399`）在本机实跑通过。 |
| **`R-M3`**<br>存量旧数据卷初始化防坑提示 | **PASS** | `environment-isolation-and-production-initialization.md`、`docs/development-environment-setup.md`、`src/backend/README.md` 均已补充明确说明：`mysql:8.0` 官方镜像初始化环境变量仅对空 `wdgc-mysql-data` 卷首次生效，存量旧卷禁止擅自删卷，须手动用既有账号在库内执行 `CREATE DATABASE` / `ALTER USER`。 |

---

## 三、测试、红线与合并安全性核验

1. **本机独立运行与技术侧自报对照**：
   - 本机隔离归档目录执行 `pytest -q --noconftest src/backend/tests/test_data_inventory.py src/backend/tests/test_reset_test_data.py`：共 79 项测试中 **`76 passed`**；其余 3 项（`test_dual_environment_design_doc_covers_all_settings_fields`、`test_apply_deletes_real_sqlite_foreign_keys_on`、`test_soft_deleted_rows_real_sqlite_fk_and_guards`）确认仅因本机缺少 `fastapi` 在导入 `app/__init__.py` 时报 `ModuleNotFoundError: No module named 'fastapi'`，其核心断言（`Settings` 108/108 覆盖与真实 `_fetch_dataset` 4 类 `is_deleted=1` SQLite FK 闭环）已由本机独立脚本实测通过。
   - 技术侧在 `.venv` 中自报：Ruff `--no-fix` 通过、79/79 聚焦测试全绿、`docker compose --env-file src/backend/env/.env.dev -f deploy/dev/docker-compose.yml config --quiet` 通过。
2. **红线核验**：`git diff --name-only 2a6fb39..7ef3c47 -- vendor/ AGENTS.md src/backend/app/` 返回空，**零改动业务代码、基线契约、`vendor/` 或仓库规则**；未执行真实库盘点/重置，未创建任何生产资源。
3. **合并 `main` 无冲突确认**：`2a6fb39..origin/main`（`9ea7220`）与 `2a6fb39..7ef3c47` 改动文件集合 **0 个重叠（无冲突合并）**。

---

## 四、后续执行提醒（不阻塞本次合并 `main`）

1. **合并与交接后续**：技术团队可将 `origin/chore/test-database-rename`（`7ef3c47`）合入 `main` 并反馈最新 `main` commit hash。
2. **本地启动补充**：各开发机按文档更新在本地 Git 忽略的 `src/backend/env/.env.dev` 中补充 `MYSQL_ROOT_PASSWORD` 后即可正常拉起开发测试 compose；如仍需处理测试库数据，执行 `scripts/reset_test_data.py --execute` 仍必须遵循规范取得项目负责人当次明确授权。
