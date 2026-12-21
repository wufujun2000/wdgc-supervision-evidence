# 提审前技术自审报告（TR-20261221-t0030-migration-drift-2）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支/提交 `be79297`（`be7929713638d683ab74d86fb85843597d397602`，对比基线 `origin/main@bac2e8a`，完整基线为 `bac2e8acb8fe33fcad0986cef56cbb75bbbe8c52`）｜**协同仓基线水位**：`a71f8cd`（`a71f8cd3b4c3bee5ea5460cc3590092417f93dbe`）

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review`
- **裁定理由**：首轮 `TR-P1-01` 已按建议根因闭环：脏版本恢复手册在 `UPDATE alembic_version` 前，以与 `app/alembic/env.py` 相同有效口径执行全模型 `compare_metadata`，并以零差异作为硬前置；非零差异会在版本写入前抛错，事务不会进入版本映射。迁移本体及 43 列升级/回退对称性复核无新增问题，本轮确定性门禁退出码为 0。
- **确定性门禁脚本（`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`
- **审查范围**：真实 `origin/main...HEAD` 共 3 个新增文件、376 行新增：新迁移、更新后的 T-0030 验证报告、首轮自审报告。自动迁移 `ac457d125bd7` 不在 HEAD 树中。相对首轮审查提交 `7374056`，本轮实质修复仅修改验证报告的恢复手册与实证描述，另把首轮报告纳入提交；新迁移未再改变。

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: f8a9b0c1d2e3 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 1 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`；最终 `[tech_self_check] result=PASS (exit=0)` |

门禁显示 `changed=7`，不是目标 diff 有 7 个提交文件。只读核对 `collect_changed_paths()` 可知，脚本合并 `origin/main...HEAD`、暂存/工作区改动及未跟踪文件；本次为 3 个提交文件加 4 个未跟踪前端 `.env*`（其中白名单 `src/platform-web/.env` 只计入范围、不产生 WARN）。上述本地文件均未读取、未修改、未纳入目标 diff，WARN 不阻断送审。

## 2. 分级问题清单（无问题则写“无”）

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **本轮未闭合问题**：无（P0/P1/P2 均无）。

### 首轮 [TR-P1-01] 闭环复核：全模型零漂移已在版本写入前 fail-closed

- **原问题**：首轮报告指出恢复脚本仅断言 43 个列注释，未比较类型、长度、空值、默认值、表注释、外键、索引及唯一约束，却在随后映射版本号，无法支撑“结构等价”。
- **代码与文档证据**：`docs/05-verification/t0030-migration-drift-verification-2026-12-21.md:126-173` 已删除旧的 `inspect(conn)` 注释断言，改为导入 `compare_metadata` 与 `MigrationContext`，通过 `ImportUtil.find_models(MappedBase)` 装载全模型；`:144-162` 配置 `target_metadata=MappedBase.metadata`、`compare_type=True`、`compare_server_default=True`、`include_name` 和 `include_object`，`:163-164` 先计算差异并执行 `assert not diffs`，`:165-169` 才执行带脏版本条件的单行 `UPDATE`。
- **口径一致性**：`src/backend/app/alembic/env.py:78-109` 使用同一 `target_metadata`、服务端默认值比较、按 `schema_qualified_table_name` 限定模型表及排除 `generated_plugin` 表。`env.py` 依赖 Alembic 当前默认开启的 `compare_type`，恢复脚本显式传 `True`，有效比较口径一致。`render_as_batch`、迁移事务策略和空迁移指令拦截不影响这里的元数据采集口径。
- **写入顺序与事务**：环境、测试库名、回环主机以及唯一脏版本断言均先于版本更新；`engine.begin()` 包裹比较和更新，非零差异在 `UPDATE` 前抛出 `AssertionError`，因此该路径不存在先写版本再验证的窗口。零差异时仅把 `ac457d125bd7` 条件映射为受控父版本 `e7f8a9b0c1d2`，脚本成功提交后才另执行正式 `upgrade head`。
- **主会话对抗实证**：主会话明确提供的 43 项非零漂移负路径在更新前失败且版本保持 `ac457d125bd7`，零差异正路径映射并升级成功，最终 `f8a9b0c1d2e3`、会话/分片行数 `10/23`、`0` 差异。上述是主会话实证，本自审没有重跑，详见第 4 节边界。
- **闭环结论**：首轮列出的漏检结构对象现由全模型 autogenerate 比较覆盖，且主会话同时给出非零和零差异两路实证；`TR-P1-01` 已闭环，不降级为新尾项。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 已对照协同仓 `DEC-001`~`DEC-005`、`RULE-01`~`RULE-04`、`STATUS.md`，以及工程仓总体架构、双环境/环境隔离规范、ADR-002、ADR-004 和 B6 契约。变更仅收敛证据上传表 ORM 注释与物理元数据并补恢复手册，不改变一期业务边界、字段/字典/命名/留存规则或契约 SSOT；B6 `--check` PASS，`vendor/` 零改动。 |
| 2. 模型、迁移与并发 | 通过 | 新迁移父版本为 `e7f8a9b0c1d2`，单头为 `f8a9b0c1d2e3`。本次实际只读调用捕获确认会话表 29 列、分片表 14 列，合计 43；冻结列名、类型、长度、空值及注释与当前模型/Mixin 零差异，upgrade/downgrade 各 43 项且注释精确互逆，回退按子表后父表。未改外键、索引、唯一约束、业务写事务或盘点/重置范围；恢复守卫 fail-closed 已闭环。 |
| 3. 权限域隔离与安全 | 通过 | 无认证、平台/租户权限、上传校验或异常响应代码变更；两表既有 `tenant_id` 边界不变。恢复示例具有 `dev`、`wdgc_supervision_test` 和回环主机三重环境断言，版本更新带唯一旧值条件，未发现硬编码密钥/Token 或生产连接信息。既有前端 `.env*` 未读取、未触碰。 |
| 4. 双轨前端与原型边界 | 不涉及 | 目标 diff 无 `src/platform-web/`、`src/tenant-web/`、`src/mp-app/` 或 `adapter.ts` 变更，无 UI 组件库、UnoCSS 或原型回传问题。 |
| 5. 测试实证与洁净度 | 通过 | 本次亲自实跑仅限确定性门禁、真实 diff/源码只读核对及无数据库的迁移调用捕获；主会话 MySQL、恢复对抗、启动和 114 项聚焦回归均明确隔离标注，未冒充本次实跑。目标树无 `ac457d125bd7`、调试残留或临时文件。`git diff --check` 仅报告必须保留的首轮报告第 3 行 Markdown 硬换行行尾空格，不涉及源码或新修复内容，不据此新增问题。 |

### 迁移与恢复专项结论

- `src/backend/app/alembic/versions/2026_12_21_0000_f8a9b0c1d2e3.py:20-69` 冻结公共列和两表定义，不导入运行时 ORM，避免历史迁移受未来模型变化污染。
- 同文件 `:72-89` 的 schema 操作仅为 `op.alter_column` 补/清注释；未夹带建表、删表、外键、索引、约束或业务数据操作，`id` 保留既有 `autoincrement=True`。
- 恢复手册没有使用会受本项目空迁移拦截器影响的 `alembic check`，而直接检查 `compare_metadata` 返回列表；该选择正确，且与首轮最小修复建议一致。
- 真实 DDL 仍可能产生元数据锁或表重建开销；10/23 行样本不是大表、高并发或生产零锁承诺。

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

1. `python3 scripts/tech_self_check.py --base origin/main`
   - 退出码 `0`；5 项原始摘要见第 1 节，最终 `result=PASS`。
2. `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src/backend src/backend/.venv/bin/python -B - <<'PY' ... PY`
   - 仅以 SQLAlchemy 元数据和捕获函数替换 `op.alter_column`，不导入 Settings、不连接数据库、不写迁移文件；退出码 `0`。
   - 实际输出：`session_columns= 29 chunk_columns= 14 total= 43`、`model_frozen_mismatches= []`、`upgrade_calls= 43 downgrade_calls= 43 exact_comment_reverse= True`；升级表序为 `session → chunk`，回退为 `chunk → session`。
3. `git diff --name-status/--stat origin/main...HEAD`、`git diff 7374056..HEAD`、`git ls-tree ...` 及 `git status --short`
   - 均为只读范围核对；确认目标 3 个新增文件、更新仅涉及恢复手册和首轮报告归档，HEAD 无 `ac457d125bd7` 文件，除既有未跟踪前端 `.env*` 外无其他本地改动。
4. `git diff --check origin/main...HEAD`
   - 退出码 `2`；唯一输出为 `docs/05-verification/internal-reviews/TR-20261221-t0030-migration-drift.md:3: trailing whitespace`。该行是首轮报告用于 Markdown 强制换行的两个行尾空格；按任务要求首轮报告保持不改，本项不是确定性门禁失败，也不影响迁移或恢复逻辑。

### 4.2 主会话实证（非本次亲自重跑）

以下仅来自主会话明确提供的信息及更新后验证报告的记录，本自审**没有亲自重跑**：

- 本地 `dev` / MySQL `8.0.46` / `wdgc_supervision_test`：修复前 43 项均为 `modify_comment`；受控升级、downgrade 和再次 upgrade 后分别为 0、43、0 差异，两表行数保持 10/23。
- 更新后的脏版本恢复手册已做双向验证：43 项非零漂移负路径在 `UPDATE` 前失败，版本保持 `ac457d125bd7`；随后恢复夹具，零差异正路径映射并升级成功，最终版本 `f8a9b0c1d2e3`、10/23 行、0 差异，无脏版本残留。
- dev 启动日志为“未检测到模型变更，不生成迁移文件”，`/api/v1/docs` HTTP 200，启动后仍 0 差异，临时服务已停止。
- 聚焦迁移、证据上传、S3 证据上传、盘点和重置测试记录为 **114 passed in 25.15s**。

### 4.3 本次未实跑 / 未覆盖范围

- 本次未连接真实 MySQL，未执行 `compare_metadata` 数据库反射、任何 `alembic upgrade/downgrade/stamp`、版本恢复或数据库写入；未启动 dev 服务，未运行 pytest、全量后端测试、前端构建或微信真机测试。
- 未覆盖 PostgreSQL、其他 MySQL 小版本、大表/高并发 DDL 锁与耗时、生产迁移、生产初始化或真实数据删除/重建；样本 10/23 行不可外推为生产零锁或性能承诺。
- 自动文件 `ac457d125bd7` 已不在工作树和提交中，本次无法逐行复核其原始文件；本次对 43 项的独立依据是冻结迁移与现行模型/Mixin 的全列静态比对及 upgrade/downgrade 调用捕获，真实库往返和恢复对抗属于主会话实证。
- 恢复负路径的独立实证采用主会话构造的 43 项注释漂移；本次未在真实库逐类注入类型、默认值、外键、索引等漂移，但其是否被纳入拦截由全模型 `compare_metadata` 的静态配置与 Alembic 语义保证，不把未逐类实跑写成已实测。
- 未读取任何 `.env*`、`docs/99-session-handoff/expert/`、历史冻结目录或协同仓禁读归档；除本报告外未修改源码、迁移、测试、其他文档或协同仓。

**送审边界**：本轮无未闭合技术自审问题，可进入第三方专家独立评审；本裁定不等同于专家放行、合入 `main` 或 T-0030 关闭。
