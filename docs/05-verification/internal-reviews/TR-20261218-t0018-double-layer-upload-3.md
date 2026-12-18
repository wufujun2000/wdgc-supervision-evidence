# 提审前技术自审报告（TR-20261218-t0018-double-layer-upload-3）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。
> **审查基准**：分支 `feat/t0018-double-layer-upload`，提交 `1b4a121`（完整 HEAD `1b4a12160609e9744f6d0f466fa5cf00288b442b`，对比基线 `origin/main` = `89dfedf`，完整 `89dfedf0b8bfc648df651055a91fbc675496fa25`）**加上工作区 6 个未提交修复文件与 1 个未跟踪新迁移**｜**协同仓基线水位**：`dbc50de4092fa98abc8e56de8be157b61b5e48b0`
> **复核性质**：第三次独立只读自审，只复核 `TR-20261218-t0018-double-layer-upload-2.md`（裁定 `Needs Rework`）所列问题在工作区最终修复中是否关闭，并检查是否仍有 `TR-P0` / `TR-P1`。前两份报告本次未读取后改写、未覆盖（审查时 SHA-256：首份 `4cf532b70695f3ba537e80220234ef61f8a40bb04cf6e91394da50f3d526e816`，第二份 `951204e11d97669849b02ce6b1e1a919dabae3e863c4459bd0058cf975e30894`）；本报告为本次唯一写入。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready with Minor Comments`
- **裁定理由**：确定性硬门禁全部通过（4 PASS + 1 WARN，退出码 0），未发现 `TR-P0` / `TR-P1`。第二份报告的 `TR-P1-01`（移动端在 `remote_uploading` 下从不调用 `complete`）已由客户端“轮询超时后调用一次 `complete`、409 刷新后停止”闭环并有 2 个 Vitest 用例；`TR-P2-01`（迁移原位修订）已通过“恢复 `d6e7f8a9b0c1` 原样 + 新增独立修订 `e7f8a9b0c1d2`”关闭；`TR-P2-02`（临时文件丢失的僵尸会话）已由 `uploading` / `failed` 转 `expired` 关闭；`TR-P2-03`（`get()` 无锁写入）已由 `lock=True` 关闭。首份报告四项关闭状态经回归核对保持不变。剩余 5 项均为 `TR-P2`（文档同步、迁移 DDL 实证、MySQL 锁顺序风险推断、测试缺口、非阻断残留），不阻断送审。
- **确定性门禁脚本（完整命令：`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要（原样记录） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: e7f8a9b0c1d2 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 12 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`；分别为 `src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`。本次未读取其内容。 |

门禁首行与末行原始输出：`[tech_self_check] repo=<工程仓路径> base=origin/main changed=32`、`[tech_self_check] result=PASS (exit=0)`。`changed` 由第二份报告的 30 增至 32，对应新增的未跟踪迁移文件与本目录下新增的自审报告。

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。

本变更无 `TR-P0`、无 `TR-P1` 问题。

### 2.1 前两份报告问题复核

| 报告与编号 | 复核结论 | 本次实证 |
| :--- | :---: | :--- |
| 第二份 TR-P1-01 移动端在 `remote_uploading` 下从不调用 `complete` | **已关闭** | `src/mp-app/src/utils/evidenceUpload.ts:421-436`：轮询循环因超时退出且状态仍为 `remote_uploading` 时调用一次 `api.complete`；抛 409 则改为 `api.get` 刷新后停止，不进入循环；返回 `failed` 抛“会话已保留，可重试完成”，仍为 `remote_uploading` 抛“仍在处理，可稍后重试”，只有 `done` 才清除本地会话。服务端对应入口：租约过期的 `remote_uploading` 可被 `complete` 重新认领（`src/backend/app/modules/mp/evidence/service.py:411-413`、`:445-469`）。新增 Vitest：`evidenceUpload.test.ts:348-358`（恢复后得到 `done`，`complete` 恰好调用 1 次、不上传分片）、`:360-371`（409 → 刷新 → 抛“远端仍在处理”，`complete` 恰好 1 次，本地会话保留）。 |
| 第二份 TR-P2-01 迁移在 revision id 不变的情况下被修订 | **已关闭** | `git show HEAD:…/2026_12_18_0000_d6e7f8a9b0c1.py` 中检索 `remote_started_at` / `finalization_token` 无命中，且 `git diff HEAD -- src/backend/app/alembic/versions/` 为空：`d6e7f8a9b0c1` 已恢复为分支两次提交中的原始内容，并自 `8ab44eb` 起未再变化。新增独立修订 `2026_12_18_0001_e7f8a9b0c1d2.py`（`down_revision = "d6e7f8a9b0c1"`，`:14`），`upgrade` 追加两个可空列（`:21-22`），`downgrade` 逆序删除（`:26-27`）；门禁确认单头为 `e7f8a9b0c1d2`。列名、类型、可空性与模型 `model.py:46-51` 一致。已执行过原始 `d6e7f8a9b0c1` 的旧库执行 `upgrade head` 即可补列。 |
| 第二份 TR-P2-02 服务端临时文件丢失后成为僵尸会话 | **已关闭（`uploading` / `failed`）** | `get()`（`service.py:321-332`）、`put_chunk`（`:349-352`）、`complete`（`:421-424`）在 `uploading` / `failed` 状态下检测聚合文件缺失即置 `expired` 并删除残留，`get()` 直接返回 `expired`，另两条路径返回 409，客户端随后 GET 得到 `expired` 并按既有契约重新建会话（`evidenceUpload.ts:300-303`）。架构文档已声明前提：`docs/03-architecture/system-architecture-design.md:208`（单实例须持久化聚合目录；多副本须同一私有持久卷或严格会话亲和）。测试 `test_evidence_upload.py:489-506`。 |
| 第二份 TR-P2-03 `get()` 无锁路径写入 `expired` | **已关闭** | `get()` 改为 `_get(session_id, lock=True)`（`service.py:323`），与 `complete()` 的认领串行化，原“过期写覆盖 `remote_uploading` 认领”的窗口不再存在；过期标记统一走 `_mark_expired`（`:251-255`，同时递增 `lock_version`）。`_cleanup_expired` 也加了 `with_for_update()`（`:266`），其 MySQL 锁顺序风险见本报告 TR-P2-03（推断，未复现）。 |
| 首份 TR-P1-01 过期会话无法自动重建 | **保持关闭** | `_mark_expired` 在 `get` / `put_chunk` / `complete` / `_cleanup_expired` 四处使用；`test_evidence_upload.py:437-486` 覆盖 GET、PUT、complete 三条过期路径。 |
| 首份 TR-P1-02 `remote_uploading` 无故障恢复出口 | **保持关闭** | 认领令牌与条件更新（`service.py:471-480`、`:506-526`、`:529-549`）；本次客户端修复后，恢复入口对真实客户端可达。 |
| 首份 TR-P1-03 临时文件未显式设置权限 | **保持关闭** | `_ensure_private_directory` / `_check_private_file` / `O_EXCL` / `O_NOFOLLOW`（`service.py:113-185`）；`test_evidence_upload.py:616-653`。 |
| 首份 TR-P2-01 默认退避与架构文档不一致 | **保持关闭** | `DEFAULT_RETRY_DELAY_MS = 1_000`（`evidenceUpload.ts:13`），与架构文档 `1s → 2s → 4s` 一致；`evidenceUpload.test.ts:247-255` 断言生产默认值。 |

### 2.2 本次待核五项的核对结果

| 待核项 | 结论 | 关键实证 |
| :--- | :---: | :--- |
| 1. 轮询超时且 `remote_uploading` 时调用一次 `complete`，409 刷新并停止，新增 2 个 Vitest | 符合 | `evidenceUpload.ts:421-436`；`evidenceUpload.test.ts:348-372`。`complete` 不经 `requestWithRetry`，网络错误直接抛出，不会重复调用。 |
| 2. 原 `d6e7` 恢复原样，新 `e7f8a9b0c1d2` 独立加列，旧库可升级 | 符合（DDL 未实跑） | 见 2.1 TR-P2-01 行；`e7f8a9b0c1d2` 的 `add_column` / `drop_column` 执行证据见 TR-P2-02。 |
| 3. 空 `remote_started_at` 的旧 `remote_uploading` 可恢复；陈旧会话优先同键 SHA 恢复，即使临时文件丢失 | 符合 | `service.py:411-413`：`remote_started_at` 为 `None` 时不拒绝；`:445-452` 把空租约视为可认领。真实适配器先 `head_object` 再决定是否读取本地文件（`s3_adapter.py:125`、`:138`）：远端对象已存在且 SHA 一致时直接复用并补 Legal Hold，不打开本地文件（`test_s3_evidence_upload.py` 的 `test_existing_same_sha_is_reused_and_hold_reasserted`）。远端对象不存在且临时文件已丢失时，`upload_file` 抛错后会话转 `failed`，再次 GET / `complete` 时转 `expired`，客户端重新建会话。`test_evidence_upload.py:509-554` 模拟 DONE 提交失败、空租约与临时文件丢失后恢复为 `done`（该用例使用不读取本地文件的假 S3）。 |
| 4. `uploading` / `failed` 临时文件丢失转 `expired`；`get` 与过期清理使用行锁 | 符合 | `service.py:321-332`、`:349-352`、`:421-424`、`:266`。 |
| 5. 架构文档声明持久化私有聚合目录与多副本约束 | 符合 | `system-architecture-design.md:208`。 |

### [TR-P2-01] 分支验证文档的用例数与 Alembic 头未随最终修复同步

- **位置与实证**：`docs/05-verification/t0018-double-layer-upload-verification-2026-12-18.md:38` 仍写“22 passed”，`:40` 仍写“`d6e7f8a9b0c1 (head)`”，`:42` 仍写“16 passed”；`:41` 的迁移往返只针对原修订。当前门禁实跑单头为 `e7f8a9b0c1d2`，测试文件静态计数为后端 `13 + 8 + 5 + 1 = 27`、移动端 `17 + 2 = 19`。
- **影响**：提审材料与代码事实不一致；新增迁移没有任何已登记的往返记录。
- **最小修复建议**：对 `e7f8a9b0c1d2` 做一次独立 SQLite 文件的 `upgrade head → downgrade d6e7f8a9b0c1 → upgrade head` 往返，然后把该文档第 38、40、42 行改为实跑后的真实数字与头修订，并在第 41 行补充新修订的往返结果。

### [TR-P2-02] 新迁移 `e7f8a9b0c1d2` 的 DDL 不在自动化测试覆盖内，且文件尚未纳入版本控制

- **位置与实证**：测试库由 `create_all` 自举再由 autogenerate 守卫比对模型（`src/backend/tests/test_migrations.py:1-8`、`:20-35`），不会执行 `e7f8a9b0c1d2` 的 `upgrade` / `downgrade`。`git status --short` 显示该迁移为未跟踪文件（`??`）。
- **影响**：列名、类型或可空性若与模型不一致，pytest 与 HTTP mock 均无法发现，只有真实 `alembic upgrade` 才会暴露。提交时若漏掉该文件，模型将比迁移多出两列，新库的认领与 DONE / failed 条件更新会因列不存在而失败。另外，任何曾在本地应用过第二份报告所指“带两列的中间版 `d6e7f8a9b0c1`”的数据库，执行 `e7f8a9b0c1d2` 会因重复列失败，需改为 `alembic stamp e7f8a9b0c1d2`。
- **最小修复建议**：提交修复时把 `2026_12_18_0001_e7f8a9b0c1d2.py` 与其余 6 个文件一并纳入；完成 TR-P2-01 所述往返并在验证文档登记；在提审说明中注明上述 `stamp` 场景。

### [TR-P2-03] `_cleanup_expired` 的范围 `FOR UPDATE` 在 MySQL 上与同租户会话状态迁移存在相反的加锁顺序（推断，未复现）

- **位置与实证**：`service.py:257-269` 对租户内全部 `uploading` / `failed` 会话执行 `SELECT … FOR UPDATE`，每次 `init` 都会触发。该扫描经二级索引定位，InnoDB 先锁二级索引记录再锁聚簇记录；而 `get()`、`put_chunk`、`complete`、`abort` 都先按唯一索引 `uuid` 锁住聚簇记录（`:244`），随后把 `status` 改为 `expired` / `remote_uploading` / `aborted` 时需要改写同一条二级索引项。
- **影响**：`[INFERENCE]` 同一租户内一个用户的 `init` 与另一个用户对未过期会话的状态迁移在时间上重叠时，两者互相等待，InnoDB 会回滚其中一个事务。后果是该请求一次性返回 5xx；客户端对 5xx 有界退避重试后可自愈，不造成数据损坏。SQLite 无行锁，现有测试无法暴露；本次未连接真实 MySQL，未做复现，发生概率未测量。
- **最小修复建议**：`_cleanup_expired` 不做范围锁定读，改为按主键的条件更新：`UPDATE … SET status='expired', error_message=…, lock_version=lock_version+1 WHERE id=:id AND status IN ('uploading','failed') AND lock_version=:loaded`，影响行数为 1 时再删除临时文件，为 0 时跳过。这样加锁顺序与其他状态迁移一致，也不再把未过期会话锁住。

### [TR-P2-04] 本次新增分支的测试缺口（非阻断）

- **位置与实证**：
  - `put_chunk`（`service.py:349-352`）与 `complete`（`:421-424`）的“`uploading` / `failed` 且临时文件缺失”分支没有被用例直接命中：`test_evidence_upload.py:489-506` 先调用 `get()` 把会话置为 `expired`，随后的 `put_chunk` 命中的是状态检查（`:343-344`）；`complete` 的该分支没有用例。
  - 经 HTTP `db_getter` 事务的“GET → `expired` → 服务内 `commit`”路径没有用例（现有用例直接调用服务层）。本次静态核对了已安装的 SQLAlchemy 2.0.51：`SessionTransaction.__exit__` 只调用 `close()`，对已显式提交的事务不会再次提交或抛错，该路径无阻断风险。
  - 恢复用的 `api.complete`（`evidenceUpload.ts:424`）未经过 `control.send`，`cancel()` 无法中止该请求。`uploadCapturedEvidence` 目前没有生产调用方，暂无用户可见影响。
- **最小修复建议**：为 `put_chunk` 与 `complete` 各补一个“临时文件缺失 → `expired` + 409”的用例；恢复用的 `complete` 视需要改经 `control.send`。

### [TR-P2-05] 非阻断残留（均非本次修复引入）

- **位置与实证**：
  - `_cleanup_expired` 只回收 `uploading` / `failed`（`service.py:263`）。进程在远端阶段中断后，若客户端不再回访，该 `remote_uploading` 会话及其临时文件（单个不超过 50 MiB）没有回收路径。
  - `abort()` 对 `remote_uploading` 一律 409（`:393-394`），包括租约已过期的会话；移动端上传工具没有任何 `abort` 调用点。
  - 分片上传中会话过期或临时文件丢失时，客户端收到 409 后刷新得到 `expired`，在 `evidenceUpload.ts:393-395` 抛错并保留本地会话，需再触发一次才自动重建。
- **最小修复建议**：后续迭代为超过会话 TTL 的 `remote_uploading` 增加回收或告警；评估是否允许对租约已过期的 `remote_uploading` 执行 `abort`；客户端在分片循环内遇到 `expired` 时可直接重建会话。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 本次修复未触碰 `src/backend/evidence_contract/`、`docs/07-contracts/`、`vendor/`（B6 与 vendor 门禁 PASS）。架构文档 `system-architecture-design.md:208` 新增聚合目录权限、持久化与多副本约束、临时文件丢失及陈旧 `remote_uploading` 的恢复口径，与代码行为一致。协同仓 `baseline/decisions/`、`baseline/domain-rules/`、`STATUS.md` 中检索 `T-0018` 无命中（“双层”命中均为水印、复审等其他语义）：15 分钟租约与 `expired` 状态不与现行决议冲突，但目前没有基线条款约束，建议随 T-0018 决议归档。 |
| 2. 模型、迁移与并发 | 通过（有备注） | 迁移保持单头 `e7f8a9b0c1d2`，`d6e7f8a9b0c1` 已恢复原样，新修订 `upgrade` / `downgrade` 对称且只加可空列。`complete` 的事务边界未变：按 `lock_version` 与可认领条件原子认领并提交租约，远端 IO 使用独立会话，DONE 与 failed 均以 `remote_uploading + finalization_token` 为条件，影响行数不为 1 即回滚。`get()` 与 `_cleanup_expired` 改为行锁后，过期写与认领不再互相覆盖。备注见 TR-P2-02（DDL 未实跑、文件未跟踪）、TR-P2-03（MySQL 锁顺序推断）。真实 MySQL 的行锁、DDL 与并发未实跑。 |
| 3. 权限域隔离与安全 | 通过 | 五个路由继续经 `require_mp_channel`，会话查询绑定租户与创建人并复核项目成员身份，只读上下文拒绝；公开响应字段不变（`test_evidence_upload.py:714-717` 断言 10 个键，不含临时路径与节点信息）。新增错误文案“聚合临时文件不可用，请重新创建上传会话”不泄露路径。临时目录 `0700`、文件 `0600` 的校验未回退。diff 中无硬编码密钥（测试仅使用 `ak` / `sk` 与 `example.invalid`）。 |
| 4. 双轨前端与原型边界 | 通过 | 本次修复只改 `src/mp-app/src/utils/evidenceUpload.ts` 及其测试；分支内 `src/mp-app` 的差异不含 `.vue` 文件，未新增 UnoCSS 类名；`platform-web`、`tenant-web`、协同仓 adapter 均未触碰。恢复逻辑不调用 `DELETE`，取消语义未改变。 |
| 5. 测试实证与洁净度 | 通过（有备注） | 后端新增 `test_missing_temp_file_expires_session_for_client_reinit`，扩展 `test_stale_remote_uploading_recovers_after_done_commit_failure`；移动端新增 2 个恢复用例。`git diff --check origin/main` 退出码 0。备注：TR-P2-01（验证文档数字过期）、TR-P2-02（迁移 DDL 无自动化覆盖、文件未跟踪）、TR-P2-04（分支缺口）。审查期间 `src/mp-app/src/pages.json` 曾短暂出现在与 `origin/main` 的差异中，随后自行消失，与第二份报告观察一致：mp-app 工具链会改写已跟踪的生成文件，提交前需确认未混入。pytest、Vitest、类型检查、lint 与 HTTP mock 本次均未实跑。 |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

1. `python3 scripts/tech_self_check.py --base origin/main`
   - **退出码 `0`**；五项摘要见第 1 节：4 PASS + 1 WARN，末行 `result=PASS (exit=0)`。
2. `git diff --check origin/main`
   - **退出码 `0`**，无空白错误输出。
3. 只读 git 命令，用于确定审查范围与迁移状态：`git status --short`、`git rev-parse HEAD` / `origin/main`、`git diff --stat origin/main`、`git diff --stat HEAD`、`git diff HEAD -- <文件>`、`git diff origin/main -- <文件>`、`git show HEAD:src/backend/app/alembic/versions/2026_12_18_0000_d6e7f8a9b0c1.py`、`git diff --stat 8ab44eb HEAD -- src/backend/app/alembic/versions/`。
4. `grep -c` 静态计数测试用例：`test_evidence_upload.py` 13、`test_s3_evidence_upload.py` 5 个函数（含参数化共 8 例）、`test_s3_adapter_paths.py` 5、`test_migrations.py` 1，合计 27；`evidenceUpload.test.ts` 17、`evidenceMultipartApi.test.ts` 2，合计 19。计数与主代理报告的“后端 27、移动端 19”一致，但通过与否是主代理的实跑结果，不是本次实测。
5. 其余结论来自对工作区源码、迁移、测试、架构文档、协同仓现行基线及已安装 SQLAlchemy 2.0.51 源码的只读静态核查。

### 4.2 本次未实跑 / 未覆盖范围

- **引用主代理证据、本次未实跑**：后端 27 项 pytest、移动端 19 项 Vitest、`ROS_E2E_MOCK=1` HTTP mock 20/20。本次只做了用例静态计数与断言内容阅读。
- 未运行 `pytest`、Vitest、ESLint、`vue-tsc` 或微信构建。
- 未执行任何 `alembic upgrade` / `downgrade`（Skill 明确禁止数据库写操作）：`e7f8a9b0c1d2` 的 DDL、往返以及旧库升级只做了静态核对。
- 未连接真实 MySQL：新列 DDL、时区比较、`FOR UPDATE` 行锁、唯一约束冲突、多请求并发以及 TR-P2-03 所述锁顺序均未验证。
- 未使用真实微信开发者工具或物理设备：`FileSystemManager.readFile(position/length)`、raw ArrayBuffer 请求、取消、断网与重启恢复均未真机验证；客户端恢复行为来自源码静态推演与单元测试阅读。
- 未使用真实 ROS 凭据，未执行任何云端写操作，未实测“手机 2MiB → 临时文件 → 5MiB S3 Multipart → VersionId + Legal Hold”完整链路；租约到期后的重认领在真实对象存储上的行为未验证。
- 未执行实例级或主账号高权绕过矩阵、真实 3 年 / 5 年留存观察、实际账单与成本核算、阿里云 OSS Object Lock 对照；T-0018 最终选型与关单不能据此报告提前完成。
- 未验证节点提交后的正式 B6 命名与元数据落库、竣工 Retention 转交及销毁审批，这些不属于本次上传传输模块的已交付实证。
