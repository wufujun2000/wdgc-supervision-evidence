# 提审前技术自审报告（TR-20261218-t0018-double-layer-upload）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。
> **审查基准**：分支/提交 `1b4a121`（完整 HEAD `1b4a12160609e9744f6d0f466fa5cf00288b442b`，对比基线 `origin/main`）｜**协同仓基线水位**：`dbc50de4092fa98abc8e56de8be157b61b5e48b0`

## 1. 总体裁定与门禁结果

- **自审裁定**：`Needs Rework`
- **裁定理由**：确定性硬门禁全部通过，无 `TR-P0` 阻断项；但静态核查发现 3 项应在送审前修复的 `TR-P1`：过期会话无法按现有契约自动恢复、`remote_uploading` 在进程/最终落库故障后可能永久卡死、私有临时文件权限依赖进程 umask。另有一项重试间隔与架构文档不一致的 `TR-P2`。
- **确定性门禁脚本（完整命令：`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要（原样记录） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: d6e7f8a9b0c1 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 11 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`；分别为 `src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`。本次未读取其内容。 |

门禁末尾原始结果为：`[tech_self_check] result=PASS (exit=0)`。另以 `git status --short --untracked-files=all` 观察到 4 个未跟踪环境文件，其中 `src/platform-web/.env` 属脚本白名单，因此不在上述 3 项 WARN 中；这些文件均不属于 `origin/main...HEAD` 的提交差异。

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。

本变更无 `TR-P0` 问题。

### [TR-P1-01] 过期会话的服务端状态与移动端恢复契约不一致，持久化会话可反复失败而无法自动重建

- **位置与实证**：
  - `src/backend/app/modules/mp/evidence/service.py:268-270`：`get()` 仅调用 `_get()` 并输出，未判断 `expires_at`；`_cleanup_expired()` 只在 `create()` 路径被调用（`service.py:203-219,228`），不会保证查询旧会话时已清理。
  - `src/backend/app/modules/mp/evidence/service.py:285-287`：写入已过期会话只返回冲突；会话仍可保持数据库状态 `uploading`，公开模型及状态注释没有 `expired` 状态。
  - `src/mp-app/src/utils/evidenceUpload.ts:287-307`：只有 GET 返回 `aborted` 或 `expired` 才清理本地会话并重新 `init`；若 GET 返回过期的 `uploading`，后续 PUT 的 409 只会刷新同一会话，不能进入重建分支。
  - `src/mp-app/src/utils/__tests__/evidenceUpload.test.ts:212-222` 通过直接伪造服务端 `status: 'expired'` 验证重建，未覆盖真实后端“仅 `expires_at` 过期、状态仍为 `uploading`”的组合；后端过期测试也只覆盖由另一次 `create()` 触发清理后的 `aborted` 状态（`test_evidence_upload.py:425-439`）。
- **影响**：用户重启或恢复一个已超过 24 小时、但尚未被其他创建请求顺带清理的本地上传会话时，可能持续经历“GET `uploading` → PUT 409 → GET `uploading`”，本地会话又一直保留，无法自动开始新会话。
- **违反口径**：架构要求“以已持久化分片为准只补缺失片，失败有界退避并支持断点续传”（`docs/03-architecture/system-architecture-design.md:204-207`）；恢复机制必须对真实服务端状态闭环，而非仅对前端自定义状态闭环。
- **最小修复建议**：统一过期语义。可在 GET/409 路径明确返回客户端识别的过期结果并保证旧临时文件受控清理，或让移动端在确认“会话已过期”的 409 后清除本地记录并重新 `init`；补充一次真实跨端契约测试，直接推进 `expires_at`，不得伪造后端不会产生的 `expired` 数据库状态。

### [TR-P1-02] `remote_uploading` 无故障恢复出口，远端成功后的最终数据库提交失败会留下永久轮询会话

- **位置与实证**：
  - `src/backend/app/modules/mp/evidence/service.py:337-340`：`complete()` 对 `remote_uploading` 一律返回 409；`service.py:322-325` 的 `abort()` 同样禁止终止。
  - `src/backend/app/modules/mp/evidence/service.py:414-421`：S3 上传与 Legal Hold 完成后才写 `done`、VersionId 和 `legal_hold_status=on`，随后执行最终 `remote_db.commit()`；若进程崩溃、连接中断或该提交失败，先前已提交的 `remote_uploading` 不会自动转为可重试的 `failed`。
  - `src/mp-app/src/utils/evidenceUpload.ts:393-424`：恢复时 `remote_uploading` 不调用 `complete`，仅轮询 GET；轮询超时后保留原会话，下一次执行仍只能轮询。
  - 现有并发测试 `src/backend/tests/test_evidence_upload.py:322-351` 只覆盖另一个请求在上传途中被 409 拒绝，未覆盖最终 DONE 落库失败、进程重启或陈旧 `remote_uploading` 的恢复。
- **影响**：对象及 Legal Hold 可能已经真实生成，但数据库始终不返回 VersionId/done；客户端无法重试同键同 SHA 的幂等恢复，也不能 abort，形成需要人工干预的卡住会话。S3 适配器虽有同键同 SHA 复用逻辑（`s3_adapter.py:122-153`），此状态下无法再次进入该逻辑。
- **违反口径**：本次交付声明“失败可重试”及“同键同 SHA 可恢复远端成功、数据库失败”的边界未覆盖最终 DONE 落库这一关键故障点。
- **最小修复建议**：为远端阶段增加带时间租约的可恢复状态机；对超时 `remote_uploading` 允许受条件锁保护的 reconcile/retry，通过同键 SHA 复核并重新读取 VersionId、重设 Legal Hold 后条件写 DONE。补充最终提交失败及重启恢复测试，并确保不会并发产生重复固化。

### [TR-P1-03] “私有”聚合临时文件未显式设置目录与文件权限

- **位置与实证**：`src/backend/app/modules/mp/evidence/service.py:107-111` 使用普通 `mkdir(..., exist_ok=True)` 与 `path.open("xb")`，未指定/修正目录 `0700`、文件 `0600` 权限，也未校验既有目录权限；实际权限完全依赖部署进程 umask。临时文件路径不通过 API 输出这一点的处理是正确的，但不等于操作系统层私有。
- **影响**：在宽松 umask 或多用户共用主机/容器卷时，原始证据聚合文件可能对应用进程之外的本地账号可读。
- **违反口径**：架构明确要求“后端在私有临时文件中”聚合原始证据（`docs/03-architecture/system-architecture-design.md:207`），权限安全不能只依赖部署环境的隐式默认值。
- **最小修复建议**：创建并校验专用目录为仅应用账号可访问（POSIX 下 `0700`），以 `0600` 独占创建临时文件；对异常既有目录/文件 fail-closed，并增加 POSIX 权限位测试。Windows 等非 POSIX 部署应明确等价 ACL 或支持边界。

### [TR-P2-01] 移动端默认退避间隔与现行架构文档不一致

- **位置与实证**：`src/mp-app/src/utils/evidenceUpload.ts:13` 为 `DEFAULT_RETRY_DELAY_MS = 250`，所以默认退避为 `250ms → 500ms → 1000ms`；`docs/03-architecture/system-architecture-design.md:206` 明确写为 `1s → 2s → 4s`。现有单测注入 `retryDelayMs: 1`，没有锁定生产默认间隔。
- **违反口径**：同分支刚更新的架构文档与生产默认实现发生直接数值漂移。
- **最小修复建议**：将默认值改为 `1000` 并增加生产默认值断言；若 250ms 是拍板后的新口径，则反向受控修订架构文档，二者只能保留一个口径。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过（有范围边界） | 真实 diff 共 24 个提交内文件，未触碰 `src/backend/evidence_contract/`、`docs/07-contracts/` 或 `vendor/`；B6 生成物门禁零漂移。源码采用客户端 2MiB、服务端私有聚合、S3 TransferConfig 5MiB，未把 2MiB 直接当 S3 Part。节点提交、B302/B304 正式元数据与对象级 3/5 年 Retention 转交仍属后续独立链路，不得凭本上传模块宣称已完成。 |
| 2. 模型、迁移与并发 | 有问题 | 新迁移为单头 `d6e7f8a9b0c1 ← c5d6e7f8a9b0`，项目/存储节点/租户 FK 为 `RESTRICT`，分片对会话为 `CASCADE`，`(session_id, chunk_index)` 唯一；downgrade 先分片后会话。init/chunk/abort 响应前 commit 已落在 `controller.py:33,58,79`，complete 在远端 IO 前提交条件状态更新。静态确认行锁、唯一约束及条件更新意图正确，但 `remote_uploading` 故障恢复缺口见 `TR-P1-02`，且真实 MySQL 行锁/并发未实跑。 |
| 3. 权限域隔离与安全 | 有问题 | `require_mp_channel` 覆盖五个路由；会话查询绑定 tenant、创建用户及软删标记，并再次核验有效企业成员、有效项目任命和项目租户归属，只读代管上下文禁止写入；平台 superuser 不能绕过这些条件。扩展名/MIME/大小、单片 SHA、完整 SHA 与 JPG/PDF/MP4 签名均有限校验；公开响应不含 temp_path、storage_node_id 或密钥。S3 上传前检查 Versioning/ObjectLock，并对返回的 VersionId 设置 Legal Hold ON；同键异 SHA 拒绝。临时文件 OS 权限缺口见 `TR-P1-03`。 |
| 4. 双轨前端与原型边界 | 有问题 | 改动仅限 `src/mp-app` 的 API、工具、测试与配置，无 `platform-web`/`tenant-web` 业务页面改动，无 Ant Design、原型 adapter 回传或新增 UnoCSS 类名。raw ArrayBuffer 经 `http.Put` 以 `application/octet-stream` 和 `X-Chunk-SHA256` 发送，微信 reader 未指定 encoding 并校验非字符串返回；恢复以 `received_chunks` 为准，取消保留会话。过期恢复和退避口径问题见 `TR-P1-01`、`TR-P2-01`。 |
| 5. 测试实证与洁净度 | 有问题 | 提交内包含后端 SQLite/假 S3、S3 SDK 假客户端及移动端 Vitest 针对性测试；无 skip/xfail、调试输出或硬编码云密钥。缺真实过期契约、最终 DONE 提交失败/重启恢复、临时文件权限位测试。`git diff --check origin/main...HEAD` 退出 0。未把提交内验证报告的既有“22 passed / 16 passed / 构建通过 / 3 次 20/20”自述计入本次独立实跑证据。 |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

1. `python3 scripts/tech_self_check.py --base origin/main`
   - **退出码 `0`**；五项摘要见第 1 节：4 PASS + 1 WARN，最终 `result=PASS`。
   - 该命令是本次唯一执行的项目测试/检查套件；Ruff、Alembic 单头和 B6 `--check` 的证据仅指此门禁输出。
2. `git diff --check origin/main...HEAD`
   - **退出码 `0`**，无空白错误输出。
3. `git diff --name-only origin/main...HEAD -- vendor src/backend/evidence_contract docs/07-contracts`
   - **退出码 `0`**，无文件输出；与门禁结论一致。
4. 其余结论来自对真实 `git diff origin/main...HEAD`、源码、迁移、测试及现行 baseline/架构/契约的只读静态核查，不冒充实跑结果。

### 4.2 本次未实跑 / 未覆盖范围

- 未重新运行 `test_evidence_upload.py`、`test_s3_evidence_upload.py`、迁移往返测试、移动端 Vitest、ESLint、`vue-tsc` 或微信构建；提交内验证文档中的历史结果不是本次独立会话的实测。
- 未使用真实微信开发者工具或物理设备；`FileSystemManager.readFile(position/length)`、raw ArrayBuffer 网络发送、取消/断网/重启恢复均未真机验证。
- 未连接真实 MySQL，未验证其 DDL、行锁、唯一约束冲突及多请求并发。
- 未使用真实 ROS 凭据，未执行任何云端写操作，未实测完整“手机 2MiB → 临时文件 → 5MiB S3 Multipart → VersionId + Legal Hold”链路。现有雨云报告只能作为随 diff 审查的历史 PoC 记录，不是本次复测。
- 未执行实例级/主账号高权绕过矩阵、真实 3 年/5 年留存观察、实际账单与成本核算、阿里云 Object Worm 对照；T-0018 最终选型与关单不能据此报告提前完成。
- 未验证节点提交后的正式 B6 命名/元数据落库、竣工 Retention 转交及销毁审批，这些不属本次上传传输模块的已交付实证。
