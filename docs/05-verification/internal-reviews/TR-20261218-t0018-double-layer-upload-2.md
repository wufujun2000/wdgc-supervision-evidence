# 提审前技术自审报告（TR-20261218-t0018-double-layer-upload-2）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。
> **审查基准**：分支 `feat/t0018-double-layer-upload`，提交 `1b4a121`（完整 HEAD `1b4a12160609e9744f6d0f466fa5cf00288b442b`，对比基线 `origin/main` = `89dfedf`）**加上工作区 6 个未提交修复文件**｜**协同仓基线水位**：`dbc50de4092fa98abc8e56de8be157b61b5e48b0`
> **复核性质**：对首份报告 `TR-20261218-t0018-double-layer-upload.md`（裁定 `Needs Rework`）所列问题的修复做第二次独立只读自审。首份报告未被改动；本报告为本次唯一写入。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Needs Rework`
- **裁定理由**：确定性硬门禁全部通过，无 `TR-P0`。首份报告的 TR-P1-01（过期语义）、TR-P1-03（私有临时文件权限）、TR-P2-01（退避间隔）经源码与测试静态核验均已真实关闭。TR-P1-02 只在服务端闭环：服务端已能用 15 分钟租约重新认领陈旧的 `remote_uploading`，但移动端在 `remote_uploading` 状态下从不调用 `complete`，这一恢复入口对真实客户端不可达，首份报告描述的“会话永久卡住”在产品路径上仍然存在，记为本报告 TR-P1-01。另有 3 项非阻断备注。

- **确定性门禁脚本（完整命令：`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要（原样记录） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: d6e7f8a9b0c1 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 11 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`；分别为 `src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`。本次未读取其内容。 |

门禁首行与末行原始输出：`[tech_self_check] repo=<工程仓路径> base=origin/main changed=30`、`[tech_self_check] result=PASS (exit=0)`。

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。

本变更无 `TR-P0` 问题。

### 2.1 首份报告问题复核

| 首份编号 | 复核结论 | 本次实证 |
| :--- | :---: | :--- |
| TR-P1-01 过期会话无法自动重建 | **已关闭** | 服务端对 `uploading`/`failed` 且超过 `expires_at` 的会话统一落 `expired` 并删除临时文件：`get()`（`service.py:315-322`）、`put_chunk`（`:334-337`）、`complete`（`:400-403`）、`_cleanup_expired`（`:247-266`）。移动端恢复入口对 `aborted`/`expired` 重建会话（`evidenceUpload.ts:300-301`）。后端 `test_evidence_upload.py:437-487` 通过真实前移 `expires_at` 覆盖 GET（`uploading` 与 `failed`）、PUT、complete 三条路径，并用独立会话核验 4 条记录的持久化状态与临时文件删除；移动端 `evidenceUpload.test.ts:212` 的 `expired` 用例现在对应服务端真实产生的状态，不再是伪造状态。残余（非阻断）：上传进行中会话过期时，PUT 收到 409 后刷新得到 `expired`，客户端在 `evidenceUpload.ts:376-385`、`:393-394` 抛错并保留会话，需用户再触发一次才自动重建。 |
| TR-P1-02 `remote_uploading` 无故障恢复出口 | **部分关闭，转本报告 TR-P1-01** | 服务端已闭环：租约过期的 `remote_uploading` 可被 `complete` 重新认领（`service.py:395-397`、`:422-444`），每次认领生成新的 `finalization_token`；DONE 与 failed 均以 `status='remote_uploading' AND finalization_token=:token` 为条件更新，`rowcount` 不为 1 即回滚（`:484-500`、`:504-523`），旧请求不能覆盖新结果。`test_evidence_upload.py:489-539` 模拟 DONE 提交失败后恢复，`:541-598` 验证旧令牌无法覆盖新结果。未闭环：移动端没有任何分支会在 `remote_uploading` 状态下调用 `complete`（详见 TR-P1-01）。 |
| TR-P1-03 临时文件未显式设置权限 | **已关闭（POSIX）** | 目录以 `0700` 创建并显式 `chmod` 抵消 umask，文件以 `0600` 独占创建并 `fchmod`；读写前校验目录必须为 `0700`、文件必须为 `0600` 的普通文件，`O_EXCL` 与 `O_NOFOLLOW` 防覆盖和符号链接，异常时 fail-closed（`service.py:110-171`）。`test_evidence_upload.py:600-638` 在 `umask 0o777` 下验证最终权限，并覆盖 `0644` 文件、`0755` 目录被拒绝以及同路径已有文件不被覆盖。非 POSIX 平台跳过权限校验，仅适用于 Linux 类部署。 |
| TR-P2-01 默认退避与架构文档不一致 | **已关闭** | `DEFAULT_RETRY_DELAY_MS = 1_000`（`evidenceUpload.ts:13`），与 `docs/03-architecture/system-architecture-design.md:206` 的 `1s → 2s → 4s` 一致；新增 `evidenceUpload.test.ts:247-255` 删除注入值后断言生产默认间隔为 `1000/2000/4000`。 |

### [TR-P1-01] 移动端在 `remote_uploading` 状态下从不调用 `complete`，服务端租约恢复对真实客户端不可达

- **位置与实证**：
  - 服务端恢复入口：`src/backend/app/modules/mp/evidence/service.py:395-397` 放行租约已过期的 `remote_uploading`，`:422-444` 原子认领新令牌。同一状态下 `abort()` 一律 409（`service.py:376-378`），包括租约已过期的会话。
  - 客户端唯一消费路径：`src/mp-app/src/utils/evidenceUpload.ts:397-399` 只在状态为 `uploading` 或 `failed` 时调用 `api.complete`；`:407-422` 对 `remote_uploading` 只做 GET 轮询，最长 `DEFAULT_POLL_TIMEOUT_MS = 60_000`（`:15`），超时后抛出“等待证据远端合并超时；会话 … 已保留，可继续恢复”并保留本地会话。恢复入口（`:300-301`）只对 `aborted`/`expired` 重建。
  - 公开响应 `EvidenceUploadSessionOutSchema`（`src/backend/app/modules/mp/evidence/schema.py:34-45`）不含租约时间或“可重新认领”标记，客户端无法据响应判断租约是否到期。
  - 移动端测试 `evidenceUpload.test.ts:298-319` 只覆盖 `remote_uploading` 轮询至 `done` 的正常路径，没有“轮询超时后重试完成”的用例；`EvidenceMultipartAPI.abort`（`src/mp-app/src/api/module_evidence/index.ts:68-72`）在上传工具中没有任何调用点。
- **影响**：远端阶段进程崩溃或 DONE 提交失败后，会话停在 `remote_uploading`。用户每次重试都是“GET → 轮询 60 秒 → 超时报错”，15 分钟租约到期后依然如此；服务端的重认领分支只能被绕过客户端直接调用接口的调用方触发。这些会话及其临时文件（单个最大 50 MiB）也不会被 `_cleanup_expired` 回收，该函数只处理 `uploading`/`failed`（`service.py:253-266`）。首份报告 TR-P1-02 所述“对象及 Legal Hold 已生成、数据库长期停在 `remote_uploading`、客户端不能重试也不能终止”在产品路径上未消除。
- **违反口径**：架构要求失败有界退避并支持断点续传（`docs/03-architecture/system-architecture-design.md:206`）；首份报告 TR-P1-02 的修复建议要求恢复机制对真实客户端闭环。
- **最小修复建议**：移动端在恢复或轮询超时且状态为 `remote_uploading` 时调用一次 `api.complete`：返回 `done` 或 `remote_uploading` 则继续轮询，收到 409（租约仍有效）则沿用现有超时提示；或由 GET 响应暴露“可重新认领”标记供客户端判断。补充对应 Vitest 用例。可同时考虑允许对租约已过期的 `remote_uploading` 执行 `abort`，让放弃上传有出口。

### [TR-P2-01] 迁移在 revision id 不变的情况下被修订，已执行过旧版修订的数据库不会获得新列

- **位置与实证**：`git diff` 显示 `src/backend/app/alembic/versions/2026_12_18_0000_d6e7f8a9b0c1.py:51-52` 的 `remote_started_at`、`finalization_token` 两列属于工作区未提交修改，而该修订已随 `8ab44eb`、`1b4a121` 提交，revision id 未变。Alembic 不会对已标记 `d6e7f8a9b0c1` 的数据库重新执行 `upgrade`。
- **影响**：任何已经执行过 HEAD 版本修订的数据库（例如开发或联调库）会缺少这两列，认领与 DONE/failed 条件更新将因列不存在而失败。此类库中若已有 `remote_uploading` 且 `remote_started_at IS NULL` 的记录，新代码下 `complete()`（`service.py:396`）与 `abort()`（`:378`）都返回 409，没有任何出口。新库不受影响。
- **最小修复建议**：分支尚未合入 `main`，可以保留原位修订，但应在提审说明中注明“已应用旧版修订的数据库需先 `downgrade d6e7f8a9b0c1` 再 `upgrade`，或手工补列”；若需保留已有数据，在 `upgrade` 中为既有 `remote_uploading` 记录回填 `remote_started_at`。

### [TR-P2-02] 服务端临时文件丢失后，未过期会话在 24 小时内成为不可恢复的僵尸会话

- **范围说明**：这是 T-0018 分支相对 `origin/main` 的既有缺口，首份报告未列出，也不是本次修复引入；因与断点续传目标直接相关，一并记录。
- **位置与实证**：`put_chunk` 经 `_write_at`（`service.py:152-163`）直接 `os.open` 临时文件，`complete` 经 `_validate_complete_file`（`:165-171`）同样直接打开；文件缺失时抛出的 `FileNotFoundError` 没有被转换为业务状态，落入通用处理器并返回“服务器内部错误”（`src/backend/app/core/exceptions.py:256-266`）。会话状态保持 `uploading`，`expires_at` 未到，不会被标记为 `expired`。客户端对 5xx 重试 3 次后报错并保留本地会话，此后对同一文件的每次重试都命中同一个无法推进的会话。
- **触发条件**：后端重新部署或容器重建导致 `BASE_DIR/tmp/evidence_uploads`（`service.py:34`）丢失；或多副本部署时请求落到不持有该文件的实例。在 `docs/03-architecture/system-architecture-design.md`、`docs/03-architecture/dual-environment-configuration-design.md`、`docs/05-verification/t0018-double-layer-upload-verification-2026-12-18.md` 中检索“单实例 / 粘性 / 多副本 / 共享存储”均无命中，未见该前提的文档声明。
- **最小修复建议**：在 `put_chunk` 与 `complete` 中识别临时文件缺失，将会话置为 `expired`（或等价终态）并清理分片登记，使客户端按现有 `expired` 契约自动重建；同时在架构或部署文档中明确临时目录必须持久化，以及一期单实例（或粘性会话、共享存储）的前提。

### [TR-P2-03] `get()` 无锁路径用 ORM 写入 `expired`，未带状态或版本条件

- **位置与实证**：`service.py:315-322` 的 `get()` 通过 `_get()` 读取（不带 `FOR UPDATE`），随后 `_mark_expired`（`:247-251`）直接修改 ORM 属性并提交。模型未配置 `version_id_col`（在 `src/backend/app/core/base_model.py` 与 evidence 模块中检索无命中），flush 生成的 UPDATE 只按主键与租户过滤。`put_chunk`、`abort`、`complete` 的状态切换都使用 `lock=True`，`get()` 是唯一不加锁的写入路径。
- **影响**：若某个 GET 在 `expires_at` 临界瞬间先读到 `uploading`，而并发的 `complete()` 恰在此之前通过过期判断并认领为 `remote_uploading`，GET 的 UPDATE 会把状态覆盖为 `expired`；远端请求随后的 DONE 或 failed 条件更新因状态不匹配而回滚并返回 409，若对象已写入则留下未被 `done` 记录跟踪的版本。窗口只有 `expires_at` 前后的毫秒级，发生概率很低。
- **最小修复建议**：把 `get()` 的过期标记改为条件更新（`WHERE status IN ('uploading','failed') AND lock_version = :loaded`，影响行数为 0 时重新读取），或与其它状态切换一致使用 `lock=True`。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 修复未触碰 `src/backend/evidence_contract/`、`docs/07-contracts/`、`vendor/`（B6 与 vendor 门禁 PASS）。默认退避改为 1000ms 后与架构文档 `1s → 2s → 4s` 一致。在协同仓 `baseline/decisions/`、`baseline/domain-rules/`、`STATUS.md` 中检索 T-0018、双层分片、上传会话均无命中：新增的 `expired` 状态与 15 分钟租约不与现行决议冲突，但目前也没有基线条款约束，建议随 T-0018 决议归档。 |
| 2. 模型、迁移与并发 | 有问题 | 事务边界清晰：认领在远端 IO 之前提交且不持有行锁，远端阶段使用独立会话，DONE 与 failed 都以状态加令牌为条件，影响行数不为 1 即回滚；旧令牌不能覆盖新结果。模型与迁移的字段、索引一致，单头不变，`downgrade` 对称。问题见 TR-P2-01（迁移原位修订）、TR-P2-03（`get()` 无锁写入）；租约恢复在客户端不可达见 TR-P1-01。真实 MySQL 的行锁与 `FOR UPDATE` 未实跑。 |
| 3. 权限域隔离与安全 | 通过（有边界） | 目录 `0700`、文件 `0600` 显式创建并校验，异常目录或文件 fail-closed，`O_EXCL` 与 `O_NOFOLLOW` 防覆盖和符号链接；非 POSIX 平台跳过校验。会话查询仍绑定租户与创建人并复核项目成员身份，只读上下文禁止访问，公开响应不含临时路径、节点 ID 或密钥。临时文件缺失的处理见 TR-P2-02。 |
| 4. 双轨前端与原型边界 | 有问题 | 修复只涉及 `src/mp-app/src/utils/evidenceUpload.ts` 及其测试，未触碰 `platform-web`、`tenant-web`、组件库、UnoCSS 或协同仓 adapter。默认退避已有生产默认值断言。问题：`remote_uploading` 状态缺少触发重试完成的分支（TR-P1-01）。 |
| 5. 测试实证与洁净度 | 有问题 | 后端新增 4 个针对性测试（过期三路径、DONE 提交失败后的租约恢复、旧令牌不可覆盖、POSIX 权限），使用 SQLite 与假 S3，断言落到持久化状态、令牌轮换和临时文件；移动端新增默认退避断言。缺少的用例：移动端租约过期后重试完成、服务端临时文件缺失、租约过期会话的 `abort`。`git diff --check origin/main` 退出码 0。分支内验证文档 `docs/05-verification/t0018-double-layer-upload-verification-2026-12-18.md:38,42` 仍写“22 passed / 16 passed”，与当前用例数不一致，提审前应同步。审查期间工作区曾短暂出现 `src/mp-app/src/pages.json`、`src/mp-app/src/components.d.ts` 的改动（非本审查产生，审查结束时已消失），提示 mp-app 工具链会改写这两个已跟踪的生成文件，提交前需确认未混入。pytest、Vitest、类型检查与 lint 本次均未实跑。 |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

1. `python3 scripts/tech_self_check.py --base origin/main`
   - **退出码 `0`**；五项摘要见第 1 节：4 PASS + 1 WARN，末行 `result=PASS (exit=0)`。
2. `git diff --check origin/main`
   - **退出码 `0`**，无空白错误输出。
3. `git status --short`、`git diff --stat`、`git diff -- <文件>`、`git diff origin/main -- <文件>`
   - 只读命令，用于确定审查范围：HEAD `1b4a121` 之上有 6 个未提交修复文件（迁移、`model.py`、`service.py`、`test_evidence_upload.py`、`evidenceUpload.ts`、`evidenceUpload.test.ts`）。
4. 其余结论来自对工作区源码、迁移、测试、架构文档及协同仓现行基线的只读静态核查，不冒充实跑结果。

### 4.2 本次未实跑 / 未覆盖范围

- 未运行 `pytest`（包括 `test_evidence_upload.py`、`test_s3_evidence_upload.py`、迁移往返测试）、Vitest、ESLint、`vue-tsc` 或微信构建。任务说明中的“26 项后端测试通过、1 次完整 HTTP mock 通过、17 项 Vitest 通过”属于上游自述，本次只做静态核对：两份证据后端测试文件静态计数为 12 + 8 = 20 个用例，移动端为 15 + 2 = 17 个用例，数量口径自洽；`test_evidence_upload.py:669-738` 确有一次经 TestClient 走通五个路由的用例，但不覆盖 GET 过期提交路径。通过与否不是本次实测结果。
- 未使用真实微信开发者工具或物理设备；`FileSystemManager.readFile(position/length)`、raw ArrayBuffer 网络发送、取消、断网与重启恢复均未真机验证。TR-P1-01 所述客户端行为来自源码静态推演。
- 未连接真实 MySQL，未验证新列的 DDL、时区比较、行锁、唯一约束冲突及多请求并发。
- 未使用真实 ROS 凭据，未执行任何云端写操作，未实测“手机 2MiB → 临时文件 → 5MiB S3 Multipart → VersionId + Legal Hold”完整链路；租约到期后的重认领在真实对象存储上的行为未验证。
- 未执行实例级或主账号高权绕过矩阵、真实 3 年 / 5 年留存观察、实际账单与成本核算、阿里云 OSS Object Lock 对照；T-0018 最终选型与关单不能据此报告提前完成。
- 未验证节点提交后的正式 B6 命名与元数据落库、竣工 Retention 转交及销毁审批，这些不属于本次上传传输模块的已交付实证。
