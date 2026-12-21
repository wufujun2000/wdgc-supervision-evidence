# 提审前技术自审报告（TR-20261221-t0030-migration-drift）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支/提交 `7374056`（`7374056a3a4a6c145c22caec79980b1bf9665b10`，对比基线 `origin/main@bac2e8a`）｜**协同仓基线水位**：`a71f8cd`（`a71f8cd3b4c3bee5ea5460cc3590092417f93dbe`）

## 1. 总体裁定与门禁结果

- **自审裁定**：`Needs Rework`
- **裁定理由**：迁移本体经本次静态核验为 43 项注释补齐且升级/回退对称，确定性门禁全部通过；但脏版本恢复手册宣称前置确认“结构与当前模型等价”，实际仅断言列注释，存在未检出其他结构漂移便改写版本号的 fail-open 缺口，记 `TR-P1-01`，建议修复后再送专家复核。
- **确定性门禁脚本（`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`
- **审查范围**：真实 diff 仅新增 `src/backend/app/alembic/versions/2026_12_21_0000_f8a9b0c1d2e3.py` 与 `docs/05-verification/t0030-migration-drift-verification-2026-12-21.md`，合计 275 行新增；自动迁移 `ac457d125bd7` 不在提交树中。

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: f8a9b0c1d2e3 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: docs/07-contracts/prd-v3-ch6-evidence-contract.md`（原输出为绝对路径） |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 1 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`；脚本最终 `[tech_self_check] result=PASS (exit=0)` |

上述 `.env*` 为既有本地用户文件，本次未读取、未修改、未纳入提交；门禁 WARN 不构成阻断项。

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **P0**：无。
- **P2**：无。

### [TR-P1-01] 脏版本恢复前置校验仅覆盖注释，与“结构等价”承诺不符

- **位置与实证**：`docs/05-verification/t0030-migration-drift-verification-2026-12-21.md:127` 要求“先逐字段确认自动版本应用后的结构与当前模型等价”；但同文件 `:140-150` 的恢复脚本只执行 `inspector.get_columns()` 并在 `:147` 断言 `actual[column.name]["comment"] == (column.comment or "")`，随后即更新 `alembic_version`。
- **违反口径**：该守卫没有比较列类型、长度、空值、默认值、自增，也没有核对表注释、外键、索引和唯一约束。若停留在 `ac457d125bd7` 的库还存在这些非注释漂移，当前脚本仍可能通过并把版本映射到 `e7f8a9b0c1d2`；而 `f8a9b0c1d2e3` 只修注释，不能清除其余漂移。因此脚本实际证明的是“43 个模型列的注释匹配”，不是前文承诺的“结构等价”。这属于恢复手册的 fail-open 边界与表述偏差；主会话在已知样本库上的成功实测不消除其他脏库路径的风险。
- **最小修复建议**：把完整结构零漂移设为 `UPDATE alembic_version` 的硬前置条件。优先复用 `app/alembic/env.py` 的 `target_metadata`、`compare_type=True`、`compare_server_default=True`、`include_name`、`include_object` 口径执行 `compare_metadata`，仅在对目标两表及全模型的预期比较结果为零后映射版本；或补齐所有上述结构对象的逐字段/逐约束断言，并将两表精确 43 列及注释集合纳入断言。任何缺失、额外或不一致均须在写版本表前失败。若只保留注释断言，则必须把“结构等价”改为真实的有限保证并明确禁止将其用于未知结构脏库。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 已对照协同仓 `DEC-001`~`DEC-005`、`RULE-01`~`RULE-04`、`STATUS.md`，以及工程仓架构、环境隔离、ADR-002 和 B6 契约。变更只修 ORM 注释对应的物理元数据并补验证文档，不改业务边界、字段/字典/留存规则、契约 SSOT 或生成物；B6 `--check` PASS，`vendor/` 零改动。 |
| 2. 模型、迁移与并发 | 有问题 | 新迁移父版本为 `e7f8a9b0c1d2`，单头为 `f8a9b0c1d2e3`。本次 AST 静态比对确认会话表 29 列、分片表 14 列，合计且去重均为 43；列名、类型、长度、空值和注释与模型及 Mixin 完全一致。以 mock 捕获 `op.alter_column` 实跑 upgrade/downgrade，各 43 项，列集合一致、注释精确互逆、类型/空值一致，仅 `id` 保留 `autoincrement=True`；回退按子表后父表顺序执行。未改外键、索引、唯一约束或业务写事务。恢复手册存在 `TR-P1-01`。 |
| 3. 权限域隔离与安全 | 通过 | 无认证、平台/租户权限、上传校验或异常响应代码变更；两表既有 `tenant_id` 模型边界不变。恢复示例具有 `dev`、`wdgc_supervision_test` 和回环主机三重环境断言，未发现密钥/Token 入库；其结构校验充分性问题已归入 `TR-P1-01`，不重复计项。 |
| 4. 双轨前端与原型边界 | 不涉及 | diff 无 `src/platform-web/`、`src/tenant-web/`、`src/mp-app/` 或 `adapter.ts` 变更，无 UI 组件库、UnoCSS 或协同仓原型回传问题；既有前端 `.env*` 未触碰。 |
| 5. 测试实证与洁净度 | 有问题 | 本次亲自实跑仅确定性门禁、只读 AST/调用捕获核验和 diff 洁净检查，未把主会话 MySQL/dev/pytest 结果冒充本次实跑。主会话已提供真实 MySQL 往返、零漂移、启动和 114 项聚焦回归证据；未发现 `ac457d125bd7` 入库、调试残留或临时文件。恢复手册的实证结论对已知样本成立，但其泛化安全表述须按 `TR-P1-01` 收敛。 |

### 迁移本体专项结论

- `src/backend/app/alembic/versions/2026_12_21_0000_f8a9b0c1d2e3.py:20-69` 冻结公共列及两表列定义，不导入运行时 ORM，避免历史迁移受未来模型变化污染。
- 同文件 `:72-89` 的唯一 schema 操作为循环调用 `op.alter_column`；upgrade 对 43 列写入模型注释，downgrade 清除同一集合注释，未夹带建表、删表、外键、索引或数据操作。
- 与 `d6e7f8a9b0c1` 原始建表迁移及 `e7f8a9b0c1d2` 两个新增列对照，43 列覆盖完整；主会话报告的 43 个 `modify_comment` 与本次静态模型比对数量一致。

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

1. `python3 scripts/tech_self_check.py --base origin/main`
   - 退出码 `0`；5 项原始摘要见第 1 节，最终 `result=PASS`。
2. `python3 - <<'PY' ... PY`（仅用 `ast` 读取新迁移、证据模型和 `base_model.py`，规范化 SQLAlchemy 类型写法后逐列比较；不导入 Settings、不连接数据库）
   - 退出码 `0`；实际输出：`session=29 chunk=14 total=43`、`unique_table_columns=43`、`model_session=29 model_chunk=14`、`name_type_nullable_comment_mismatches=[]`。
3. `src/backend/.venv/bin/python - <<'PY' ... PY`（加载迁移模块并以捕获函数替换 `op.alter_column`，直接调用 upgrade/downgrade；不连接数据库）
   - 退出码 `0`；实际输出：`upgrade_alter_column=43 downgrade_alter_column=43`、`column_sets_equal=True comments_exact_reverse=True types_nullable_equal=True`、`id_autoincrement_preserved=True non_id_autoincrement_options=0`、`upgrade_tables=session,chunk downgrade_tables=chunk,session`。
4. `git diff --check origin/main...7374056a3a4a6c145c22caec79980b1bf9665b10`
   - 退出码 `0`，无 whitespace 错误输出。另以 `git diff --name-status` 确认仅上述两份新增文件，以 `git ls-tree` 确认提交树无 `ac457d125bd7` 文件。

### 4.2 主会话实证（非本次亲自重跑）

以下结果来自主会话告知及 `docs/05-verification/t0030-migration-drift-verification-2026-12-21.md` 的记录，本自审仅核对其报告内证据链，**没有亲自重跑**：

- 本地 dev / MySQL `8.0.46` / `wdgc_supervision_test`：修复前 43 项均为 `modify_comment`，受控升级后 `compare_metadata=0`；downgrade 重现 43 项，重新 upgrade 再归零，两表行数保持 10/23。
- 已应用 `ac457d125bd7` 且自动文件删除后的守卫式恢复路径已执行成功，最终版本为 `f8a9b0c1d2e3`、无脏版本残留、零漂移；本报告对该恢复脚本通用前置守卫另有 `TR-P1-01`。
- dev 启动日志为“未检测到模型变更，不生成迁移文件”，`/api/v1/docs` 返回 HTTP 200，启动后仍零漂移，临时服务已停止。
- 聚焦命令覆盖迁移、证据上传、S3 证据上传、盘点和重置测试，主会话记录为 **114 passed in 25.15s**。

### 4.3 本次未实跑 / 未覆盖范围

- 本次未连接真实 MySQL，未执行任何 `alembic upgrade/downgrade/stamp`、`compare_metadata`、数据库写入或版本恢复；未启动 dev 服务，未运行 pytest、全量后端测试、前端构建或真机测试。
- 未覆盖 PostgreSQL、其他 MySQL 小版本、大表/高并发 DDL 锁与耗时、生产迁移和生产初始化；主会话的 10/23 行样本不能外推为零锁或大表耗时承诺。
- 自动文件 `ac457d125bd7` 已不在工作树与提交中，本次无法对其原始文件逐行独立复核；“精确覆盖 43 项”的本次独立依据是迁移与现行模型/Mixin 的静态全列比对及 upgrade/downgrade 调用捕获，原始自动迁移全为 `modify_comment` 及真实库零漂移属于主会话实证。
- 未读取任何前端 `.env*`、禁读评审目录或历史冻结目录；未修改源码、迁移、测试、其他文档及协同仓。

**收口要求**：修复 `TR-P1-01` 后，应对更新后的恢复手册重新进行只审查证；真实数据库重跑仍须取得相应授权，不得由本只读自审代为执行。
