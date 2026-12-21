# T-0030 dev 自动迁移 `ac457d125bd7` 证据模型漂移收敛验证报告

| 项目 | 内容 |
| :--- | :--- |
| 日期 | 2026-12-21 |
| 工作分支 | `fix/t0030-migration-drift` |
| 基线 | `origin/main@bac2e8acb8fe33fcad0986cef56cbb75bbbe8c52` |
| 原受控单头 | `e7f8a9b0c1d2` |
| 新受控单头 | `f8a9b0c1d2e3` |
| 真实验证库 | 本地 `dev` / MySQL `8.0.46` / `wdgc_supervision_test` |
| 结论 | **PASS**：43 项漂移全部为列注释缺失；手写前向迁移已对齐，真实库往返、脏版本恢复、dev 启动零自动迁移、聚焦回归与确定性门禁均通过。未合入 `main`，待独立复核。 |

## 1. 根因与范围结论

1. `d6e7f8a9b0c1` 创建两张证据上传表时未写任何列注释；`e7f8a9b0c1d2` 新增 `remote_started_at`、`finalization_token` 时也未写注释。运行模型则通过 `ModelMixin`、`UserMixin`、`TenantModelMixin` 和证据模型为全部字段定义了中文注释。
2. 将本地库从 `ac457d125bd7` 回退到 `e7f8a9b0c1d2` 后，真实 MySQL 反射显示两表注释数分别为 `0/29`、`0/14`；`compare_metadata` 返回 **43 项，全部为 `modify_comment`**。应用受控修复后注释数为 `29/29`、`14/14`，差异为 **0**。
3. `ac457d125bd7` 的 `upgrade` 对上述 43 个字段执行 `alter_column(..., comment=模型注释)`；`downgrade` 反向清除注释。它不含 `create_/drop_`、外键、唯一约束或索引操作。`autoincrement=True` 仅保留 `id` 既有定义，不构成新增自增差异。
4. 外键、索引和 `NAMING_CONVENTION` **不是本次自动迁移的触发原因**：真实库外键已使用约定名称；过长的分片会话外键名按 SQLAlchemy/MySQL 规则确定截断为 `fk_biz_evidence_upload_chunk_session_id_biz_evidence_upl_9c00`，并非匿名 `ibfk_*`。`storage_node_id` 上额外的同名索引是 MySQL 自动建立的外键支撑索引。
5. 本次不改变列类型、长度、空值、默认值、自增、外键、索引、表注释、业务行或应用行为；不修改公共模型、历史迁移、盘点/重置脚本。

## 2. 逐字段差异对照表

统一口径：`∅` 表示真实库修复前无列注释；每行均为 `ac457d125bd7` 检出并由 `f8a9b0c1d2e3` 受控补齐的一项 `modify_comment`。类型、空值及自增在修复前后保持不变。

### 2.1 `biz_evidence_upload_session`（29 项）

| 字段 | 来源迁移 | MySQL 类型 / 空值 | 修复前 → 模型及受控迁移注释 |
| :--- | :--- | :--- | :--- |
| `project_id` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 项目ID |
| `storage_node_id` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 服务端选定的S3存储节点ID |
| `filename` | `d6e7f8a9b0c1` | VARCHAR(255) / NOT NULL | ∅ → 原始文件名 |
| `normalized_ext` | `d6e7f8a9b0c1` | VARCHAR(8) / NOT NULL | ∅ → 规范化扩展名 |
| `file_size` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 完整文件字节数 |
| `sha256` | `d6e7f8a9b0c1` | VARCHAR(64) / NOT NULL | ∅ → 完整文件SHA256 |
| `content_type` | `d6e7f8a9b0c1` | VARCHAR(128) / NOT NULL | ∅ → 证据ContentType |
| `chunk_size` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 客户端分片字节数 |
| `total_chunks` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 客户端分片总数 |
| `temp_path` | `d6e7f8a9b0c1` | VARCHAR(1024) / NOT NULL | ∅ → 私有聚合临时文件路径 |
| `status` | `d6e7f8a9b0c1` | VARCHAR(24) / NOT NULL | ∅ → uploading/remote_uploading/done/failed/expired/aborted |
| `expires_at` | `d6e7f8a9b0c1` | DATETIME / NOT NULL | ∅ → 会话过期时间(UTC) |
| `remote_key` | `d6e7f8a9b0c1` | VARCHAR(512) / NOT NULL | ∅ → 确定性S3对象键 |
| `remote_started_at` | `e7f8a9b0c1d2` | DATETIME / NULL | ∅ → 本次远端最终化租约开始时间(UTC) |
| `finalization_token` | `e7f8a9b0c1d2` | VARCHAR(64) / NULL | ∅ → 本次远端最终化唯一令牌 |
| `remote_version_id` | `d6e7f8a9b0c1` | VARCHAR(128) / NULL | ∅ → S3对象版本ID |
| `legal_hold_status` | `d6e7f8a9b0c1` | VARCHAR(16) / NOT NULL | ∅ → 证据LegalHold状态(pending/on) |
| `error_message` | `d6e7f8a9b0c1` | TEXT / NULL | ∅ → 脱敏失败原因 |
| `lock_version` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 状态机乐观锁版本 |
| `tenant_id` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 所属监理企业租户ID |
| `id` | `d6e7f8a9b0c1` | INTEGER / NOT NULL / AUTO_INCREMENT | ∅ → 主键ID |
| `uuid` | `d6e7f8a9b0c1` | VARCHAR(64) / NOT NULL | ∅ → UUID全局唯一标识 |
| `is_deleted` | `d6e7f8a9b0c1` | TINYINT(1) / NOT NULL | ∅ → 是否已删除(0:未删除 1:已删除) |
| `created_time` | `d6e7f8a9b0c1` | DATETIME / NOT NULL | ∅ → 创建时间 |
| `updated_time` | `d6e7f8a9b0c1` | DATETIME / NOT NULL | ∅ → 更新时间 |
| `deleted_time` | `d6e7f8a9b0c1` | DATETIME / NULL | ∅ → 删除时间 |
| `created_id` | `d6e7f8a9b0c1` | INTEGER / NULL | ∅ → 创建人ID |
| `updated_id` | `d6e7f8a9b0c1` | INTEGER / NULL | ∅ → 更新人ID |
| `deleted_id` | `d6e7f8a9b0c1` | INTEGER / NULL | ∅ → 删除人ID |

### 2.2 `biz_evidence_upload_chunk`（14 项）

| 字段 | 来源迁移 | MySQL 类型 / 空值 | 修复前 → 模型及受控迁移注释 |
| :--- | :--- | :--- | :--- |
| `session_id` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 上传会话ID |
| `chunk_index` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 0-based分片序号 |
| `chunk_size` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 分片字节数 |
| `sha256` | `d6e7f8a9b0c1` | VARCHAR(64) / NOT NULL | ∅ → 分片SHA256 |
| `tenant_id` | `d6e7f8a9b0c1` | INTEGER / NOT NULL | ∅ → 所属监理企业租户ID |
| `id` | `d6e7f8a9b0c1` | INTEGER / NOT NULL / AUTO_INCREMENT | ∅ → 主键ID |
| `uuid` | `d6e7f8a9b0c1` | VARCHAR(64) / NOT NULL | ∅ → UUID全局唯一标识 |
| `is_deleted` | `d6e7f8a9b0c1` | TINYINT(1) / NOT NULL | ∅ → 是否已删除(0:未删除 1:已删除) |
| `created_time` | `d6e7f8a9b0c1` | DATETIME / NOT NULL | ∅ → 创建时间 |
| `updated_time` | `d6e7f8a9b0c1` | DATETIME / NOT NULL | ∅ → 更新时间 |
| `deleted_time` | `d6e7f8a9b0c1` | DATETIME / NULL | ∅ → 删除时间 |
| `created_id` | `d6e7f8a9b0c1` | INTEGER / NULL | ∅ → 创建人ID |
| `updated_id` | `d6e7f8a9b0c1` | INTEGER / NULL | ∅ → 更新人ID |
| `deleted_id` | `d6e7f8a9b0c1` | INTEGER / NULL | ∅ → 删除人ID |

### 2.3 非字段项核对

| 对象 | 真实库核对结果 | 处置 |
| :--- | :--- | :--- |
| 会话表 3 个外键 | 项目、存储节点、租户外键均使用 `fk_biz_evidence_upload_session_*` 约定名；列与目标表和模型一致 | 不变 |
| 分片表 2 个外键 | 会话、租户外键的列、目标表及删除规则与模型一致；长名称确定截断 | 不变 |
| 会话表索引 | 模型声明索引均一致；另有 MySQL 为 `storage_node_id` 外键自动建立的支撑索引 | 不变 |
| 分片表索引 / 唯一约束 | 普通索引、`uuid` 唯一索引及 `(session_id, chunk_index)` 唯一索引一致 | 不变 |
| 两表表级注释 | `证据双层分片上传会话`、`证据上传已接收分片` 与模型一致 | 不变 |

## 3. 收敛方案与理由

新增手写迁移 `src/backend/app/alembic/versions/2026_12_21_0000_f8a9b0c1d2e3.py`，`down_revision=e7f8a9b0c1d2`：

- 固定两张表 43 个字段的类型、空值和注释，`id` 显式保留自增；`upgrade` 补注释，`downgrade` 仅清除这些注释。
- 不导入运行时 ORM 模型，避免未来模型变化反向污染历史迁移；复用既有迁移的公共列辅助函数模式。
- **不原样提交自动文件**：自动文件未经审查且包含大量重复渲染；其 revision、文件名和文件内容均未进入提交。
- **不回改已应用的 `d6/e7`**：仅修改历史文件无法修复已经停在旧 head 的数据库；新增前向迁移可同时覆盖新装与存量路径。
- **不删除模型注释**：注释是有效元数据，删除会损失模型文档并波及公共 Mixin 的其他使用方。

## 4. 存量数据影响评估

| 阶段 | 会话表行数 | 分片表行数 | 版本 / 注释差异 |
| :--- | ---: | ---: | :--- |
| 初次只读检查（已应用自动版本） | 10 | 23 | `ac457d125bd7`；0 |
| 自动文件回退到受控父版本 | 10 | 23 | `e7f8a9b0c1d2`；43 × `modify_comment` |
| 受控迁移首次升级 | 10 | 23 | `f8a9b0c1d2e3`；0 |
| 受控迁移 downgrade | 10 | 23 | `e7f8a9b0c1d2`；43 × `modify_comment` |
| 受控迁移再次 upgrade | 10 | 23 | `f8a9b0c1d2e3`；0 |
| 无自动文件的脏版本恢复后 | 10 | 23 | `f8a9b0c1d2e3`；0，无 `ac457d125bd7` 残留 |

- 所有 DDL 只修改列注释；不改变数据编码语义、主键值、上传会话状态或分片归属。上述真实行数在每个阶段保持不变。
- MySQL 执行 `ALTER COLUMN` 仍可能产生短时元数据锁或表重建开销；本库样本仅 10/23 行，未做高并发、大表锁耗时验证。生产如未来初始化，应按正常迁移窗口执行，不把本测试结论扩大为零锁承诺。
- 未删库、未清库、未导出数据，未操作生产环境。

## 5. 已应用自动版本的恢复手册

### 5.1 自动文件仍存在时（本机实际执行）

```bash
cd src/backend
ENVIRONMENT=dev .venv/bin/alembic downgrade e7f8a9b0c1d2 < /dev/null
# 确认版本为 e7f8a9b0c1d2 后，清理未跟踪自动文件，再升级受控 head
ENVIRONMENT=dev .venv/bin/alembic upgrade head < /dev/null
```

### 5.2 自动文件已删除、库中仍只有 `ac457d125bd7` 时（已实测）

`alembic stamp e7f8a9b0c1d2` 在此状态会实际失败：`Can't locate revision identified by 'ac457d125bd7'`，因此不能使用 stamp 作为恢复承诺。必须先以与 `app/alembic/env.py` 相同的 `compare_metadata` 口径证明**全模型 0 差异**（而非只检查注释），再在本地测试库单行事务中把脏版本映射到其受控父版本：

```bash
cd src/backend
ENVIRONMENT=dev PYTHONPATH=. .venv/bin/python - <<'PY'
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text
from app.config.setting import settings
from app.core.base_model import MappedBase
from app.utils.import_util import ImportUtil

assert settings.ENVIRONMENT.value == "dev"
assert settings.DATABASE_NAME == "wdgc_supervision_test"
assert settings.DATABASE_HOST in {"127.0.0.1", "localhost"}
ImportUtil.find_models(MappedBase)
engine = create_engine(settings.DB_URI, echo=False)
with engine.begin() as conn:
    assert conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == ["ac457d125bd7"]

    def include_name(name, type_, parent_names):
        if type_ == "table":
            return parent_names["schema_qualified_table_name"] in MappedBase.metadata.tables
        return True

    def include_object(obj, name, type_, reflected, compare_to):
        return not (type_ == "table" and getattr(obj, "info", {}).get("generated_plugin"))

    context = MigrationContext.configure(
        conn,
        opts={
            "target_metadata": MappedBase.metadata,
            "compare_type": True,
            "compare_server_default": True,
            "include_name": include_name,
            "include_object": include_object,
        },
    )
    diffs = compare_metadata(context, MappedBase.metadata)
    assert not diffs, f"Refuse version mapping with {len(diffs)} metadata differences"
    result = conn.execute(
        text("UPDATE alembic_version SET version_num = :controlled WHERE version_num = :dirty"),
        {"controlled": "e7f8a9b0c1d2", "dirty": "ac457d125bd7"},
    )
    assert result.rowcount == 1
engine.dispose()
PY
ENVIRONMENT=dev .venv/bin/alembic upgrade head < /dev/null
```

实测结果：写入版本表前的全模型 `compare_metadata=0` 硬门禁通过，版本映射与正式升级成功；最终仅 `f8a9b0c1d2e3`，无脏版本残留，升级后仍为 0 差异。另以 43 项注释差异构造非零漂移分支，脚本按预期在 `UPDATE` 前失败且版本号保持 `ac457d125bd7` 不变，证明 fail-closed；随后恢复测试夹具并完成上述零差异成功路径。本卡选择并验证“平滑回退”路径，未执行删库重建。

## 6. 实跑命令与结果

| 验证项 | 命令 / 方式 | 实测结果 |
| :--- | :--- | :--- |
| 严格单头 | `cd src/backend && ENVIRONMENT=dev .venv/bin/alembic heads < /dev/null` | `f8a9b0c1d2e3 (head)`，仅 1 个 |
| 新迁移静态检查 | `.venv/bin/ruff check --no-fix <新迁移>`；`.venv/bin/ruff format --check <新迁移>` | All checks passed；1 file already formatted |
| 真实库升级 | `ENVIRONMENT=dev .venv/bin/alembic upgrade head < /dev/null` | `e7f8a9b0c1d2 → f8a9b0c1d2e3`；43/43 注释匹配；0 差异 |
| 真实库往返 | `alembic downgrade e7f8a9b0c1d2` → `alembic upgrade head` | 回退重现 43 个注释差异；再升级 0 差异；行数不变 |
| 脏版本恢复 | 第 5.2 节全模型 0 差异硬门禁 → 单行版本映射 → `upgrade head` | 正路径通过，恢复前后均 0 差异；43 项非零漂移负路径在写版本表前阻断且版本不变；最终无 `ac457d125bd7` |
| dev 启动 | `ENVIRONMENT=dev SERVER_HOST=127.0.0.1 SERVER_PORT=18001 DEBUG=false WORKERS=1 .venv/bin/python main.py run --env=dev` | 启动日志“未检测到模型变更，不生成迁移文件”；`/api/v1/docs` HTTP 200；启动后仍 0 差异；临时服务已停止 |
| 聚焦回归 | `.venv/bin/pytest -q tests/test_migrations.py tests/test_evidence_upload.py tests/test_s3_evidence_upload.py tests/test_data_inventory.py tests/test_reset_test_data.py < /dev/null` | **114 passed in 25.15s** |
| 确定性门禁 | 仓库根目录 `python3 scripts/tech_self_check.py --base origin/main` | **PASS / exit 0**；单头、B6、增量 Ruff、vendor 均 PASS；3 个既有未跟踪 `.env*` 仅 WARN，未纳入提交 |

`compare_metadata` 使用 `MigrationContext` 与 `app/alembic/env.py` 相同的 `target_metadata`、`compare_type=True`、`compare_server_default=True`、`include_name` 和 `include_object` 口径，直接返回差异列表长度；未使用会被本项目空迁移拦截器影响的 `alembic check`。

## 7. 盘点与重置脚本核对

- `scripts/data_inventory.py` 和 `scripts/reset_test_data.py` 使用硬编码表、列及外键依赖清单；本迁移不改变任何其读取或删除的列、行归属、外键或数据分类，故**无需代码同步**。
- 两者聚焦测试已包含在上述 **114 passed** 中；未执行真实数据重置（默认 dry-run 之外的删除操作不属于本卡授权）。
- 两脚本现有表清单本就不含证据上传会话/分片表；本卡未借注释修复扩张其数据治理范围，也未把该既有边界描述为已覆盖。

## 8. 未覆盖边界与送审状态

1. 真实 DDL 仅覆盖本机 MySQL `8.0.46`；未对 PostgreSQL 或其他 MySQL 小版本执行该迁移，相关单元测试仍使用既有隔离 SQLite/内存 Redis。
2. 未执行全量后端测试，仅运行本卡要求的迁移、证据上传、S3 证据上传、盘点和重置聚焦套件。
3. 未测大表/高并发下的 DDL 锁与耗时，未执行生产迁移、真实数据删除或数据库重建。
4. 自动文件已从受控 `versions/` 清理，不进入提交；既有前端 `.env*` 保持原状。本分支仅用于独立复核，**不代表已合入 `main`，T-0030 在专家放行前保持未关闭**。
