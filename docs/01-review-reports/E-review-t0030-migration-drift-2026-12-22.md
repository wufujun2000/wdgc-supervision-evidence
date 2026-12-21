# `T-0030` dev 自动迁移 `ac457d125bd7` 证据模型漂移收敛独立复核报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0030`**（`P1-本周必做`，关联既有未关闭卡 **`T-0015 #33`**） |
| 复核对象 | 工程仓分支 **`origin/fix/t0030-migration-drift`**（送审 HEAD **`db4d9c034a9438e46749a37986371814d48ab763`** / `db4d9c0`，对比基线 **`origin/main@bac2e8acb8fe33fcad0986cef56cbb75bbbe8c52`** / `bac2e8a`，共 `3` 个提交 `7374056` / `be79297` / `db4d9c0`、`4` 个新增文件 `+464` 行，零修改既有代码） |
| 复核依据 | ① 飞书看板 `T-0030` DoD；<br>② 验证报告 `docs/05-verification/t0030-migration-drift-verification-2026-12-21.md`（分支 `db4d9c0`）；<br>③ 技术内部两轮自审 `TR-20261221-t0030-migration-drift.md`（`Needs Rework` / `TR-P1-01`）与 `TR-20261221-t0030-migration-drift-2.md`（`Ready for Expert Review`）；<br>④ 协同仓现行 `baseline/`、`STATUS.md`、`task-board-protocol.md` 与 `dual-layer-expression.md`；<br>⑤ **2026-12-22 项目负责人确认拍板口径**。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、迁移脚本、测试代码或协同仓文件：<br>1. 逐文件审阅 `origin/main..origin/fix/t0030-migration-drift` 全部 4 个新增文件（`+464` 行）及关联既有迁移、`env.py`、`base_model.py`、`setting.py`、`initialize.py`、`data_inventory.py`、`reset_test_data.py`；<br>2. 在本机执行独立 Python AST 迁移图谱解析、43 列模型 ↔ 迁移 ↔ 报告逐字交叉核验及内存模拟 `upgrade()`/`downgrade()` 调用捕获；<br>3. 如实标注环境边界：本机无 `src/backend/.venv`（缺 `pydantic`/`alembic`/`ruff`/`pytest`/`uv`），未本地重跑 `scripts/generate_prd_ch6_contract.py --check`（实测报 `ModuleNotFoundError: No module named 'pydantic'`）、`scripts/tech_self_check.py`、真实 MySQL 8.0.46 往返与恢复对抗、`dev` 启动及 114 项 `pytest` 聚焦回归；上述运行时结果采信技术团队分支验证报告及二轮自审留痕。 |
| **最终裁定** | **`Approve with Minor Comments` —— 0 Blocker / 1 P1 / 2 P2**<br>放行 `fix/t0030-migration-drift`（`db4d9c0`）；按项目负责人 2026-12-22 拍板，技术团队合入 `main` 前在 `f8a9b0c1d2e3.py` 补齐 2 行 SQLite 跳过守卫（`[T-0030-E-P1-01]`），跑通门禁与聚焦回归后直接合入 `main`，**免专家二次复核**。 |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：技术团队把上次启动开发后端时自动多出来的那次数据库变更彻底查清了：它只是给两张证据上传表补齐了 43 项中文字段说明，没有改动业务数据、表之间的关联、索引或权限。修复改用受控的手写迁移脚本补齐，没有把未审查的自动文件混进代码库；同时按内部自审意见加固了“脏版本号恢复脚本”，要求全库结构完全一致才允许改版本号，避免误掩盖其他隐患。经我方独立核对，没有阻断合入的硬伤；只需技术团队在合入主线前顺手补上 2 行“遇到本地 SQLite 数据库时跳过改注释”的兼容保护（与项目前两次同类迁移保持一致），跑通检查与相关测试即可直接合入主线，无需再送专家二次复核。
- **【精准口径与锚点（给 Agent / 开发看）】**：审阅目标为 `origin/fix/t0030-migration-drift@db4d9c0`（相对 `origin/main@bac2e8a` 新增 `src/backend/app/alembic/versions/2026_12_21_0000_f8a9b0c1d2e3.py`、`docs/05-verification/t0030-migration-drift-verification-2026-12-21.md` 及两份 `internal-reviews/TR-20261221-t0030-migration-drift{,-2}.md`）。独立只读核验确认 18 份迁移单头 `f8a9b0c1d2e3`、43/43 列与运行模型零差异、`upgrade`/`downgrade` 严格互逆、无 `ac457d125bd7` 文件混入、`TR-P1-01` 已通过 `compare_metadata=0` fail-closed 闭环。裁定 **`Approve with Minor Comments`**（0 Blocker / 1 P1 / 2 P2）；按负责人 2026-12-22 拍板处置 `[T-0030-E-P1-01]`（合入前补 2 行 SQLite 守卫，免二审）、`[T-0030-E-P2-01]`（关单留痕显式回链 `T-0015 #33`）与 `[T-0030-E-P2-02]`（仅作运维顺序提示留痕）。

---

## 二、核心五维独立核验表（5/5 PASS）

| 核验维度 | 结论 | 独立核验代码锚点与实证 |
| :--- | :---: | :--- |
| **1. Alembic 迁移图谱与单头完整性** | **PASS** | • AST 独立解析 `origin/fix/t0030-migration-drift` 全部 **18 份**迁移文件：唯一单头 **`f8a9b0c1d2e3`**（`down_revision = "e7f8a9b0c1d2"`），无多头、无断链；<br>• 递归核查提交树文件列表：`ac457d125bd7` 相关文件命中为 **`[]`**，自动生成文件未混入 Git。 |
| **2. 43 列全量跨检与往返对称性** | **PASS** | • 独立 AST 解析 [`model.py`](../../src/backend/app/modules/mp/evidence/model.py) 与 [`base_model.py`](../../src/backend/app/core/base_model.py)（`ModelMixin`/`TenantModelMixin`/`UserMixin`），并与内存桩执行 `f8a9b0c1d2e3.py` 捕获的 43 次 `upgrade` / 43 次 `downgrade` 调用及验证报告 §2 逐行对照：<br>• **`biz_evidence_upload_session`（29 列）＋ `biz_evidence_upload_chunk`（14 列）= 43 列**，列名、类型/长度/时区、可空性、中文注释、无 `server_default`、仅 `id` 保留 `autoincrement=True`、升级/回退注释严格互逆、表序 `session→chunk` / `chunk→session` 全部 **43/43 一致（0 mismatches）**；<br>• 迁移冻结列定义，不导入可变运行时 ORM 模型；报告 §2 标注来源迁移与 `d6e7f8a9b0c1`/`e7f8a9b0c1d2` 完全对应。 |
| **3. 非字段项根因核验** | **PASS** | • 对照 [`d6e7f8a9b0c1.py`](../../src/backend/app/alembic/versions/2026_12_18_0000_d6e7f8a9b0c1.py) 与 [`e7f8a9b0c1d2.py`](../../src/backend/app/alembic/versions/2026_12_18_0001_e7f8a9b0c1d2.py)：两张表均覆盖了 `ModelMixin.__table_args__`；11+9 个索引、1 个联合唯一约束（`uq_biz_evidence_upload_chunk_session_index`）、5 个外键（经 [`env.py`](../../src/backend/app/alembic/env.py#L23) `target_metadata.naming_convention` 渲染）及 2 张表级注释均与模型一致，确认根因确为仅缺 43 项列注释（排除前期匿名外键与 `NAMING_CONVENTION` 怀疑）。 |
| **4. §5.2 脏版本恢复手册 fail-closed 复核** | **PASS** | • 逐行对照 [`env.py`](../../src/backend/app/alembic/env.py#L84-L110) 与 [`setting.py`](../../src/backend/app/config/setting.py#L27-L422)：`settings.ENVIRONMENT.value`、`settings.DATABASE_NAME`、`settings.DATABASE_HOST`、`settings.DB_URI` 属性均正确匹配；<br>• 首轮 `TR-P1-01` 已闭环：脚本使用与 `env.py` 一致的 `target_metadata`、`compare_type=True`、`compare_server_default=True`、`include_name`、`include_object` 计算全模型 `compare_metadata`，在 `engine.begin()` 事务内先断言 `assert not diffs`，失败即在 `UPDATE alembic_version` 之前抛出并回滚，且带 `dev` / 测试库名 / 回环主机三重护栏及旧版本号唯一条件。 |
| **5. 洁净度与双仓红线守界** | **PASS** | • `origin/main..origin/fix/t0030-migration-drift` 仅新增上述 4 个文件（0 修改既有文件）：零 `vendor/`、零冻结目录、零 B6 契约源码与生成物、零 `.env*`/密钥/真实地址改动；`main` 未被提前合入；<br>• 两轮自审 `TR-20261221-t0030-migration-drift{,-2}.md` 诚实区分主会话实证与自审只读核验边界。 |

---

## 三、分级问题清单与 2026-12-22 项目负责人已拍板处置（0 Blocker / 1 P1 / 2 P2）

### 1. `[T-0030-E-P1-01]`（Minor / P1）新迁移缺少 SQLite 方言跳过守卫

- **【通俗说明（给人看）】**：本地测试常用的 SQLite 数据库本身不支持直接修改字段注释，所以项目里前两次纯改列注释的迁移脚本都专门写了“如果是 SQLite 就直接跳过”的保护。这次新迁移漏加了这 2 行保护，虽然不影响当前 MySQL 开发测试库和普通单元测试，但以后如果有人在非空 SQLite 库上从旧版本逐步升级或做全链迁移回放测试，走到这里会报错。趁还没合入主线，补上这 2 行最干净稳妥。
- **【精准锚点（给 Agent / 开发看）】**：
  - 缺陷位置：`origin/fix/t0030-migration-drift@db4d9c0` 中 `src/backend/app/alembic/versions/2026_12_21_0000_f8a9b0c1d2e3.py` 的 `_alter_comments()`（L68–L79）对 43 列循环调用裸 `op.alter_column(..., comment=...)`，未判断方言也未使用 `batch_alter_table`。
  - 既有惯例对照：[`2026_12_05_2358_a3b4c5d6e7f8.py`](../../src/backend/app/alembic/versions/2026_12_05_2358_a3b4c5d6e7f8.py#L31-L32)（L31–L32 / L61–L62）与 [`2026_12_09_1600_b4c5d6e7f8a9.py`](../../src/backend/app/alembic/versions/2026_12_09_1600_b4c5d6e7f8a9.py#L58-L59)（L58–L59 / L70–L71）均对 `sqlite` 显式跳过改注释；[`base_model.py`](../../src/backend/app/core/base_model.py#L38) 承诺兼容 SQLite / MySQL / PostgreSQL。
  - 触发边界：不影响 MySQL 8.0 升级/回退、不影响 PostgreSQL、不影响当前 SQLite `create_all() + stamp("head")` 单测路径（[`test_migrations.py`](../../src/backend/tests/test_migrations.py#L20-L35)）；仅在非空 SQLite 库执行 `alembic upgrade/downgrade` 经过 `f8a9b0c1d2e3` 或做 SQLite 全链迁移回放时触发 `NotImplementedError`。
  - 最小修复方案：在 `_alter_comments()` 入口增加 2 行（MySQL / PostgreSQL DDL 零变化）：
    ```python
    if op.get_bind().dialect.name == "sqlite":
        return
    ```
- **【已确认处置（2026-12-22 项目负责人拍板）】**：**不挂载 `T-0015`**；要求技术团队在合入 `main` 前于 `f8a9b0c1d2e3.py` 的 `_alter_comments()` 入口补齐上述 2 行 SQLite 方言跳过守卫，跑通门禁（`python3 scripts/tech_self_check.py --base origin/main`）与相关测试后直接合入 `main`，**免专家二次复核**。

### 2. `[T-0030-E-P2-01]`（Low / P2）盘点/重置脚本 DoD 闭环指针须显式回链 `T-0015 #33`

- **【通俗说明（给人看）】**：本卡任务说明里要求核对数据盘点与测试重置脚本是否需要同步。本次迁移只补中文字段说明，不破坏这两个脚本现有功能，确实不用为此改脚本；但这两张证据上传表本身还没被纳入盘点/重置范围（此前已经登记在预备总清单第 33 条），而且测试库里目前已有 10 条上传记录，若在第 33 条实施前尝试重置清理该测试企业，会被数据库外键保护拦住。建议关单时明确写上回链，避免误以为这两张表已经覆盖。
- **【精准锚点（给 Agent / 开发看）】**：[`scripts/data_inventory.py`](../../scripts/data_inventory.py#L116-L160) 与 [`scripts/reset_test_data.py`](../../scripts/reset_test_data.py#L96-L112) 当前未覆盖 `biz_evidence_upload_session` / `biz_evidence_upload_chunk`；验证报告 §7 已诚实声明该既有边界。
- **【已确认处置（2026-12-22 项目负责人拍板）】**：**关单留痕显式回链既有未关闭项 `T-0015 #33`（`T-0024-P2-04`），不重复挂载。**

### 3. `[T-0030-E-P2-02]`（Low / P2）脏版本恢复运维顺序警示

- **【通俗说明（给人看）】**：如果其他开发机或测试环境的本地库还停留在已经删掉的临时版本号 `ac457d125bd7`，恢复时必须先跑验证报告里的恢复脚本，绝对不能直接启动开发后端；否则后端启动内置的旧版清理逻辑会把版本号表删空并尝试从头建表，导致启动直接报错。
- **【精准锚点（给 Agent / 开发看）】**：[`src/backend/app/scripts/initialize.py`](../../src/backend/app/scripts/initialize.py#L100-L124) 中 `__clear_unresolvable_alembic_version()` 会直接 `DELETE` 无法解析的 `alembic_version` 记录，紧接着 L85 执行 `command.upgrade(alembic_cfg, "head")` 在非空库重放全链建表失败（属既有上游骨架逻辑，非 `T-0030` 引入）。
- **【已确认处置（2026-12-22 项目负责人拍板）】**：**仅作运维顺序提示留痕，不返工、不挂载。**

---

## 四、专家亲自实证项 vs 受环境限制未覆盖边界

| 验证项 | 验证主体与方式 | 结果与客观边界 |
| :--- | :--- | :--- |
| **`origin/main..origin/fix/t0030-migration-drift` 全量静态跨检** | **专家亲自执行** | 全部 4 个新增文件（`+464` 行）范围合规、零修改既有代码、五维核验 **5/5 PASS**，检出 0 Blocker / 1 P1 / 2 P2。 |
| **Alembic 18 份迁移 DAG 与零残留校验** | **专家亲自实跑（Python AST）** | 18 份迁移唯一单头 `f8a9b0c1d2e3`（`down_revision = e7f8a9b0c1d2`）；提交树 `ac457d125bd7` 文件命中 `[]`。 |
| **43 列全量 AST 跨检与内存调用捕获** | **专家亲自实跑（Python AST + 内存 stub）** | `session` 29 列 + `chunk` 14 列 = 43 列，与 `model.py`/`base_model.py` 0 mismatches；`upgrade`/`downgrade` 各 43 次调用、注释精确互逆、`id` 自增保留、表序正确；报告 §2 43 行 0 mismatches。 |
| **B6 契约 `--check` / `tech_self_check.py` / `ruff`** | **受本机环境限制未复跑** | 本机无 `src/backend/.venv`（缺 `pydantic`/`alembic`/`ruff`/`pytest`/`uv`）；实测 `python3 scripts/generate_prd_ch6_contract.py --check` 报 `ModuleNotFoundError: No module named 'pydantic'`（已核验本分支零触碰 B6 契约源码与生成物）。门禁 `exit 0` 采信分支验证报告与二轮自审留痕。 |
| **真实 MySQL 8.0.46 往返 / §5.2 恢复对抗 / dev 启动 / 114 项 `pytest`** | **受本机环境限制未复跑** | 本机无 MySQL 实例与 `.venv` 运行环境；采信技术团队 `7374056`/`be79297`/`db4d9c0` 验证报告与看板实测留痕。 |
| **未覆盖外部边界（双方均未实跑）** | **诚实边界声明** | PostgreSQL、其他 MySQL 小版本、大表/高并发 DDL 锁与耗时、生产迁移与生产初始化均未执行；10/23 行样本不可外推为生产零锁承诺。 |

---

## 五、放行条件与看板流转要求

1. **技术团队合入前 3 步（免专家二次复核）**：
   - 在 `src/backend/app/alembic/versions/2026_12_21_0000_f8a9b0c1d2e3.py` 的 `_alter_comments()` 入口补齐 2 行 `if op.get_bind().dialect.name == "sqlite": return`；
   - 复跑 `python3 scripts/tech_self_check.py --base origin/main`（确保 exit 0）与聚焦回归测试（含 `tests/test_migrations.py` 等）；建议顺带验证一次 SQLite 下 `_alter_comments()` 直接返回无报错；
   - 合入工程仓 `main` 并推送 `origin/main`。
2. **关单前看板回填要求**：
   - 将最终合入 `main` 的 Commit Hash、补齐守卫后的门禁/测试实跑结果回填至飞书看板 **`T-0030`**；
   - 在关单留痕中**显式回链既有未关闭项 `T-0015 #33`（`T-0024-P2-04`）** 及保留 §5.2 先恢复后启动 dev 的运维提示；
   - 将 **`T-0030`** 状态改为 `待确认关闭` 并转球 **`项目负责人`** 验收关单。
3. **红线声明**：本报告仅写入工程仓专家白名单路径（`docs/01-review-reports/`），未修改任何业务/迁移/测试代码，未触碰 `vendor/`、历史冻结目录、`docs/99-session-handoff/tech/` 或协同仓文件。
