# 提审前技术自审报告（TR-20261225-t0032-b3a-evidence-core-remediation）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：返修提交 `d6d514e`（`d6d514e27e7f4f767c2399574847bb52af1e7128`，父提交 `26af94d`；对比范围 `26af94d..d6d514e`，10 个文件 `+630 / -84`）｜门禁脚本解析到的基线 `origin/main@d13d83b`｜**协同仓基线水位**：本轮未刷新（任务边界禁止访问协同仓，如实标注，不作任何核验声明）

> - **报告性质**：对专家复核报告 `E-review-t0032-b3a-evidence-core-2026-12-25.md`（`git show d13d83b:...`，裁定 `Request Changes`）所列 `E-P0-01`、`E-P0-02`、`E-P1-01`、`E-P2-01`（3 项）返修结果的只读复审。
> - **审查者立场**：未参与编码的独立只读内审会话；未修改任何源码、迁移、测试、配置或协同仓文件，仅新建本报告。所有结论来自本轮真实 `git diff`、源码与测试代码阅读、依赖库源码阅读及本轮实跑的门禁输出。
> - **实证归属**：第 5 节把"本轮亲自实跑""主代理提供""smol 提供"三类证据分列；未经本轮亲手运行的测试一律不写"已通过"。
> - **基线漂移说明**：`origin/main` 在分支基点 `fec5f67` 之后多 1 个提交 `d13d83b`（专家复核提交，`git diff --stat fec5f67 d13d83b` 为 2 个文档文件 `+118 / -11`），分支未包含该提交；本轮差异的禁改路径扫描与之零重叠。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review`
- **裁定理由**：本轮亲自实跑确定性门禁退出码 `0`，5 项检查无 `FAIL`（1 项 `WARN` 为工作区既有未跟踪环境文件提醒，返修提交未包含）。专家所列 2 项 P0、1 项 P1、1 组 3 项 P2 经逐项对照差异、源码与测试代码均已闭环；修复引入的回归专项（事务提交边界、提交后 ORM 访问、清理与最终化竞争、错误响应与日志、非创建人 `SZ` 行为）静态核查未发现 P0/P1/P2 问题，仅有 2 项不阻断的 P3 备注。测试套件本轮未实跑（任务边界禁止数据库写操作），裁定依据是静态核对加主代理与 smol 提供的实证，边界见第 5 节。

- **确定性门禁脚本**：命令 `python3 scripts/tech_self_check.py --base origin/main`，退出码 `0`

| 检查项 | 状态 | 本轮实跑摘要（原样摘录） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: a9b0c1d2e3f4 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 38 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development` |

门禁脚本首行输出 `[tech_self_check] repo=<本仓路径> base=origin/main changed=50`，末行 `[tech_self_check] result=PASS (exit=0)`。`WARN` 的 3 个提醒均为用户既有未跟踪环境文件（第 4 个未跟踪文件 `src/platform-web/.env` 在脚本白名单内故未列出）；本轮 `git diff --name-only 26af94d d6d514e` 对 `evidence_contract/`、`docs/07-contracts/`、`vendor/`、`docs/01-review-reports/`、`docs/99-session-handoff/`、`.env*`、迁移目录的扫描结果为 `ZERO_FORBIDDEN_PATHS`。

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **P0**：无。
- **P1**：无。
- **P2**：无。

以下 2 项为 P3 备注，不阻断送审，是否随行处理由专家裁定。

### [TR-P3-01] `seal` 的 `tampered` 阻断分支自身不写审计，与 `preview` 的同类分支不对称

- **位置与实证**：`src/backend/app/modules/mp/evidence/media_service.py:753-758` 新增分支直接抛 `409 EX-15`，未调用 `_audit`；同文件预览路径 `:912-932` 对同一状态会先写 `evidence_preview`/`result="blocked_tampered"`/`severity="high"` 审计再提交并抛错。
- **影响**：新增文案"系统已阻断提交固化并记录安全审计"中"已记录安全审计"目前只由 `verify_media_hash` 置 `tampered` 时的 `evidence_hash_verify` 审计（`:995-1018`）成立，固化被阻断这一次尝试本身不留痕。属可读性与审计对称性问题，不构成越权或数据风险。
- **最小修复建议**：仿照 `:914-931` 在抛错前补一条 `event_type="evidence_seal"`、`result="blocked_tampered"` 的审计并 `commit()`；或把文案改为不承诺审计。

### [TR-P3-02] 节点状态闸门位于幂等返回之前，节点闭环后重试固化返回 409 而非幂等 200

- **位置与实证**：`media_service.py:745` 的 `_enforce_node_media_gate` 先于 `:751` 的 `if media.status == "sealed": return` 执行；`create_draft` 中 `:486` 同样先于"上传会话已关联则原样返回"的幂等分支。
- **影响**：创建人在媒体已固化、节点随后变为 `closed_normal`/`closed_rectified`（或 `pending_rectify` 且提交人非本人）后重试 `seal`，得到 `409`/`403` 而非 `200`。仅在响应丢失后重试且节点恰好已变更时出现，刷新后状态正确。
- **说明**：该次序与既有"项目在监校验先于幂等返回"（`:749-751`，返修前已存在）的写法一致，也符合专家 `E-P1-01` 的字面要求（"在 `create_draft` 与 `seal_media` 校验节点状态"），故不作为缺陷；如需严格幂等，可把节点闸门移到 `sealed` 幂等返回之后（创建人校验保持在幂等返回之前不变）。

### 2.1 专家问题逐项闭环表

| 专家编号 | 闭环结论 | 代码锚点（`src/backend/app/modules/` 下） | 回归锚点（`src/backend/tests/`） | 证据归属 |
| :--- | :---: | :--- | :--- | :--- |
| `E-P0-01` 非创建人 `draft`/`sealed` 越权固化及 `tampered` 草稿 | 已关闭 | `mp/evidence/media_service.py:747-748` 创建人校验位于 `:751` 幂等返回之前；`:753-758` `tampered` 草稿返 `409 EX-15`（`error_codes.EVIDENCE_INTEGRITY_MISMATCH`，`common/error_codes.py:42`） | `test_t0032_evidence_media.py:1765`（`SP2`/`SZ` 对 `SP1` 的 `00` 非清单、`SA2` 对 `SA1` 的清单与跨类别应急演练，`draft` 与 `sealed` 均断言 `403`、无元数据回显、`attested_at` 不变；创建人幂等 `200`）、`:1841`（`tampered` → `409 EX-15`）、`:1156`（既有用例改为断言 `SZ` 非创建人 `403`） | 本轮静态核对；用例运行结果见主代理实证 |
| `E-P0-02` `remote_uploading` 孤儿回收与活跃租约保护 | 已关闭 | `mp/evidence/service.py:299` 租约截止；`:304-320` 候选条件（`expires_at <= now` 且 `remote_started_at` 为空或早于截止）；`:323-339` CAS 条件 `id + lock_version + status + finalization_token + expires_at + 租约`（`token` 为 `NULL` 时用 `IS NULL`）；`:354-355` 仅 `rowcount == 1` 时删除临时文件 | `test_evidence_upload.py:520`（超时租约被置 `expired`、`lock_version 4→5`、文件删除；活跃租约与未过 `expires_at` 两条保持 `remote_uploading` 且文件保留） | 本轮静态核对（含与 `complete()` 认领条件的逐项比对 `:539-550`）；用例运行结果见主代理实证 |
| `E-P1-01` 节点终态与 `pending_rectify` 跨 `SA` | 已关闭 | `mp/evidence/media_service.py:292-311` `_enforce_node_media_gate`：非 `pending`/`pending_rectify` 返 `409`；`pending_rectify` 且 `SA` 且 `submitted_by_user_id != user_id` 返 `403 NODE_DUTY_ROLE_FORBIDDEN`（与 `tenant/project_node/service.py:467-473` 整改闭合写法一致）；调用点 `:486`（`create_draft`）、`:745`（`seal_media`） | `test_t0032_evidence_media.py:1860`（两种闭环状态 × 草稿/固化均 `409`）、`:1896`（`SA2` 挂草稿/固化本人旧草稿/固化 `SA1` 草稿均 `403 NODE_DUTY_ROLE_FORBIDDEN`；`SA1`、`SP`、`SZ` 放行） | 本轮静态核对；用例运行结果见主代理实证 |
| `E-P2-01.1` `no-store` 辅助函数单源与日志分级 | 已关闭 | 新增 `mp/evidence/response.py:10-41`；`mp/evidence/media_controller.py:20,115-116,132-133` 与 `tenant/evidence/controller.py:14,71-72,88-89` 改用共用实现，两处私有重复函数已删除且全仓无残留引用；`response.py:17` `status_code >= 500` 记 `error`、其余记 `warning`，与全局处理器 `core/exceptions.py:172-173` 的分级规则一致 | `test_t0032_evidence_media.py:1941`（`mp`/`tenant` 路由 4xx → `WARNING`、5xx → `ERROR`，响应字段集合、`no-store`、无物理键/URL 泄露） | 本轮静态核对；用例运行结果见主代理实证 |
| `E-P2-01.2` MySQL `json_valid` 守卫 | 已关闭（真实库行为依据 smol 实证） | `tenant/member/service.py:467-470` MySQL 分支改为 `and_(json_valid(detail) == 1, json_unquote(json_extract(...)) == str(project_id))`；`list_tenant_audit` 的计数与列表查询（`:502,508`）共用该条件 | `test_t0032_b2_maintenance.py:256-335`（MySQL 方言编译断言；SQLite/PostgreSQL 分支不变；计数与列表两条语句均含守卫） | 本轮静态核对；真实 MySQL `8.0.46` 只读 `SELECT` 结果见 smol 实证 |
| `E-P2-01.3` 创建会话 `commit()` 失败清理临时文件 | 已关闭 | `mp/evidence/service.py:403-409`：`_out()` 与 `commit()` 移入 `try`，任何异常均 `_unlink(temp_path)`；`mp/evidence/controller.py:31-33` 不再另行 `commit` | `test_evidence_upload.py:922`（模拟 `commit` 抛错后临时目录无 `.part`、会话行未落库、`commit` 仅调用 1 次） | 本轮静态核对；用例运行结果见主代理实证 |

## 3. 回归专项核查（修复引入面）

| 专项 | 结论 | 核查要点 |
| :--- | :---: | :--- |
| 事务提交边界（`init` 的 `commit` 下沉到服务层） | 无回归 | 生产路径事务范围不变：请求级会话由 `core/dependencies.py:28` 的 `session.begin()` 上下文管理，返修前后均在响应前同一事务内提交，只是位置从控制器移到 `create()`。本轮阅读依赖库源码（`sqlalchemy 2.0.51`，`engine/util.py:135-170`、`orm/session.py:1442-1449`）确认：上下文内已 `commit` 的事务处于 `CLOSED`，退出时既不重复提交也不抛错。`commit` 失败时会话行随请求事务回滚、临时文件已删除；若提交结果不可判定而行已落库，后续 `get`/`put_chunk`/`complete` 的"临时文件不可用"分支会将其置 `expired`。 |
| `commit` 后 ORM `expire`/`refresh` | 无回归 | `seal_media`（`media_service.py:828-831`）改为 `refresh` → 构造输出 → `commit` → 返回已构造对象，提交后不再访问 ORM 属性；在 `EXPIRE_ON_COMMIT=True`（`config/setting.py:109` 默认 `False`）下同样安全。`create()`（`service.py:403-406`）在提交前完成 `_out()`。返修前的次序是先 `commit` 再 `refresh`/构造，新次序还消除了"已提交但输出构造失败"的窗口。 |
| 孤儿清理与 `complete()` 竞争 | 无回归 | `_cleanup_expired` 的 `remote_uploading` 判定与 `complete()` 的可认领条件（`service.py:539-550`）使用同一组谓词和同一租约常量 `REMOTE_UPLOAD_LEASE`；清理的 `UPDATE` 带 `lock_version` 快照值，`complete()` 认领会递增 `lock_version` 并更换 `finalization_token`，任一方先落库另一方即 `rowcount == 0`。三种交错均已核对：清理先成功 → `complete` 读到 `expired` 返 `409`；`complete` 先持行锁 → 清理的 `UPDATE` 等待后因版本不符放弃；`complete` 认领已提交且上传超租约 → 清理置 `expired`，在途上传结束时 `done` 更新因状态不符失败（`:623-641`），不会覆盖，与返修前既有的租约重认领语义一致。 |
| 错误响应字段与日志泄密 | 无回归 | `response.py:35-40` 仅输出 `msg/code/status_code/error_code`，`data` 恒为 `None`；日志仅含 `media_id` 与上述四个字段，不含 `object_key`、`version_id`、预签名 URL 或物理路径。`seal` 的 `403`/`409` 走全局处理器，非创建人无法获得元数据。 |
| 非创建人 `SZ` 行为与既有测试 | 无冲突 | `seal_media` 现仅创建人可固化；`delete_draft`（`media_service.py:851-852`）仍允许本项目 `SZ` 移除他人草稿，这是专家指定方案（创建人校验无 `SZ` 例外）与返修前既有删除规则叠加后的结果，属有意的不对称而非缺陷，提请专家知悉。既有用例 `:1156` 已同步改为断言 `SZ` 非创建人 `403`；其余 `seal_media` 调用点（`:1062-1182`、`:1249`、`:1890-1937`）均为创建人本人。`src/mp-app` 中检索固化接口调用零命中，小程序端无受影响调用点。 |
| 既有测试适配 | 一致 | `create()` 自行提交后，在 `db.begin()` 上下文内继续发 SQL 会被依赖库拒绝，故 `test_evidence_upload.py:272` 由 `db.begin()` 改为普通会话；其余 `create()` 调用点（`:216`、`:376`、`:830`）均不在 `db.begin()` 内，`_make_upload_session` 直接构造模型不经 `create()`，不受影响。 |

## 4. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 差异仅 7 个后端源码文件与 3 个测试文件；`evidence_contract/`、`docs/07-contracts/`、`vendor/` 零触碰，B6 生成物一致；修复内容与专家指定方案逐项对应 |
| 2. 模型、迁移与并发 | 通过 | 无迁移与模型改动，Alembic 单头不变；孤儿回收为条件 `CAS` 且仅命中时删文件；`init` 提交边界在生产路径等价；`seal` 输出构造先于提交 |
| 3. 权限域隔离与安全 | 通过 | 非创建人固化在幂等返回之前被拒，`00` 非清单与 `SA` 隔离不再被穿透；节点终态与整改范围校验落地；错误响应与日志无敏感字段；`.env*` 未入库 |
| 4. 双轨前端与原型边界 | 不涉及 | 返修提交无前端文件改动 |
| 5. 测试实证与洁净度 | 通过 | 每项修复均有对应回归用例，覆盖专家列出的复验标准；无调试代码、无 `skip`/`xfail`、无临时文件；用例运行结果见第 5 节（非本轮实跑） |

## 5. 实跑验证与未覆盖声明

### 5.1 本轮亲自实跑

- `python3 scripts/tech_self_check.py --base origin/main`：退出码 `0`，5 项摘要见第 1 节（原样摘录）。
- `git diff 26af94d d6d514e`（源码与测试共 10 个文件）全文阅读；`git rev-parse d6d514e^` 确认父提交为 `26af94d`；`git status --short --untracked-files=no` 无已跟踪文件改动。
- 差异路径禁改区扫描（`evidence_contract/`、`docs/07-contracts/`、`vendor/`、`docs/01-review-reports/`、`docs/99-session-handoff/`、`.env*`、迁移目录）：`ZERO_FORBIDDEN_PATHS`。
- 全仓检索：旧私有 `_no_store_error`/`_no_store_json` 零残留；`EVIDENCE_INTEGRITY_MISMATCH`、`NODE_DUTY_ROLE_FORBIDDEN` 常量存在；`src/mp-app` 无固化接口调用。
- 阅读依赖库源码核对事务上下文退出语义（见第 3 节）。

### 5.2 主代理提供（非本轮实跑，未经本轮复现）

- 提交前在 `src/backend` 运行六个受影响测试文件，结果 `98 passed / 1` 个既有 Pydantic 警告；提交前门禁脚本 `PASS`，仅未跟踪 `.env*` 提醒（提交均未包含）。

### 5.3 smol 提供（非本轮实跑，未经本轮复现）

- `UploadCleanup` 的 `json_valid` 守卫已在本机 MySQL `8.0.46` 用真实只读 `SELECT` 验证：合法 JSON（数字与字符串两种取值）返回预期行，非法 JSON、`NULL`、空串、非匹配项目均被排除且无 `Error 3141`；临时脚本已删除。

### 5.4 本轮未实跑 / 未覆盖范围

- 未运行 `pytest`（任务边界禁止数据库写操作），第 2.1 节所有用例的通过状态均来自主代理实证，本轮仅确认用例代码与修复意图一致。
- 未连接真实 MySQL，`json_valid` 守卫在真实库上的行为仅依据 smol 实证；本轮仅核对了 SQL 编译与条件组合。
- 孤儿清理与 `complete()` 的并发行为为静态推演，未做多进程或真实数据库锁竞争下的复现。
- 未验证真实 S3/ROS 端到端链路、微信开发者工具与真机。
- 协同仓基线水位本轮未刷新；专家报告引用的协同仓水位（`origin/main@503f48b`）仅作转引，未核验。
- 分支与 `origin/main@d13d83b` 的合并未实际演练。
