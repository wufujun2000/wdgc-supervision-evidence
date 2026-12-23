# 提审前技术自审报告（TR-20261224-t0032-b3a-evidence-core）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支/提交 `fec5f67`（`fec5f672864a58d7e5f98b59f0e5875b2229b1e0`，对比基线 `origin/main@fec5f67`）｜**协同仓基线水位**：`a71f8cd`（`a71f8cd3b4c3bee5ea5460cc3590092417f93dbe`，`main`）
>
> - **变更形态**：分支头与基线同一提交，全部待审内容为工作树未提交变更——已跟踪文件 25 个（`+1188 / -210`），未跟踪新增 7 个源码/迁移文件、`src/backend/app/modules/tenant/evidence/` 目录与 3 个新测试文件。审查覆盖这些文件相对 `origin/main` 的全部差异。
> - **审查者立场**：独立只读内审（未参与编码的干净会话）。所有结论来自本次真实 `git diff`、源码阅读与本次实跑输出；主代理提供的实证单列于第 4.2 节，不冒充本次实跑。
> - **对照口径**：协同仓 `DEC-004`、`DEC-005`、`STATUS.md`；工程仓 `ADR-004`、`docs/07-contracts/prd-v3-ch6-evidence-contract.md`；冻结 PRD 快照 `tmp/t0032-prd-v1.1.md`（§5.4~§5.6、§5.8、§7.4、§8.3、§8.4）；执行契约 `local://t0032-execution-plan.md`。
> - **非目标护栏**：本报告不建议本卡修改 `evidence_contract/` 或 RULE-03、不做 B3-B 导出、不替代 T-0028 独立锁服务。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready with Minor Comments`
- **裁定理由**：确定性门禁 5 项全部通过（1 项 WARN 为用户既有未跟踪环境文件提醒，非本卡引入）；未发现 P0/P1。模型、迁移、两阶段媒体生命周期、权限域隔离、EX-11 渠道守卫、时钟漂移、受控预览与即时哈希均与执行契约及 DEC-004/DEC-005/ADR-004 一致，执行计划各切片 DoD 均有对应实现与针对性测试。3 项 P2 为非阻塞尾项：其中 1 项属计划缺口（后端已停止输出的字段仍被小程序端类型与 PoC 页引用），建议提交前登记。
- **确定性门禁脚本（`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: a9b0c1d2e3f4 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: docs/07-contracts/prd-v3-ch6-evidence-contract.md`（原输出为绝对路径） |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 34 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`；脚本最终 `[tech_self_check] result=PASS (exit=0)` |

上述 3 个 `.env*` 文件修改时间均为 11 月 16 日，早于本卡工作，属用户既有本地环境文件；本次未读取、未修改。**提交时须确保不被 `git add` 纳入**（`git status --short` 当前显示为未跟踪）。

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **P0**：无。
- **P1**：无。

### [TR-P2-01] 后端已移除的上传会话字段仍被小程序端消费（计划缺口）

- **位置与实证**：`src/backend/app/modules/mp/evidence/schema.py` 的 `EvidenceUploadSessionOutSchema` 已删除 `remote_key`、`remote_version_id`（符合契约"公共输出不得暴露 `object_key/version_id/temp_path`"）。但消费侧未同步：
  - `src/mp-app/src/api/module_evidence/index.ts:27-28` 仍声明 `remote_key: string | null`、`remote_version_id: string | null`；
  - `src/mp-app/src/utils/evidenceUpload.ts:280-281` 读取 `session.remote_key` / `session.remote_version_id`；
  - `src/mp-app/src/utils/evidenceCapture.ts:100-101` 与 `src/mp-app/src/subPages/evidence-poc/index.vue:326-329` 继续透传并展示"对象键 / VersionId"；
  - `src/mp-app/src/utils/__tests__/evidenceUpload.test.ts:32-33,78-79,330` 的夹具仍携带这两个字段。
- **影响**：运行时这两个属性恒为 `undefined`（类型声明为 `string | null`，与实际响应不符）；PoC 页面将固定显示 `-`。本次逐一核对小程序端非测试代码，**未发现以这两个字段作为完成判定或流程门禁的逻辑**，故不构成功能中断。
- **违反口径**：ADR-004 §2.3"内部物理键不是新增 B 字段…客户端不得自行拼接物理键"与执行契约的输出收敛要求已在后端落地，但前端契约消费者未随之后迁移；执行契约切片 A~D 的允许写入范围不含 `src/mp-app`，属计划缺口而非实现缺陷。
- **最小修复建议**：主代理登记尾项（或在后续小程序卡同步）：从 `EvidenceMultipartSession`、`EvidenceUploadResult`、采集记录与 PoC 页移除这两个字段并更新夹具。本卡不扩大范围。

### [TR-P2-02] 媒体服务在提交后访问 ORM 属性，与仓内 m-05 约定不一致

- **位置与实证**：`src/backend/app/modules/mp/evidence/media_service.py`
  - `:666-667`：`await self.db.commit()` 后 `EvidenceMediaOutSchema.model_validate(media)`；
  - `:845-846`：`delete_draft` 提交后读取 `media.id`；
  - `:1006-1012`：`verify_media_hash` 提交后读取 `media.id`、`media.sha256`。
- **对照**：仓内既有约定见 `src/backend/app/modules/tenant/project/service.py` 注释"m-05：`EXPIRE_ON_COMMIT=True` 时 commit 后属性过期，先生成响应再提交"及回归 `src/backend/tests/test_tenant_adr001.py::test_expire_on_commit_config_safe`；同文件 `seal_media`（`:795-797`）已使用 `commit` 后 `refresh` 的安全写法。
- **影响**：当前 `Settings.EXPIRE_ON_COMMIT` 默认 `False`（`src/backend/app/config/setting.py:109`），**现有配置下无运行时影响**；仅当该开关置为 `True` 时，上述 3 处会因属性过期触发隐式刷新而失败。
- **最小修复建议**：与 `seal_media` 对齐——提交前构造响应，或提交后 `refresh`。

### [TR-P2-03] 篡改阻断缺少机器可读错误码，且本地异常分支跳过全局处理器的告警日志

- **位置与实证**：
  - `media_service.py:893-898`、`:976-981`：哈希不一致以 `RET.CONFLICT` 抛出，未设置 `error_code`；`src/backend/app/common/error_codes.py` 无对应的 EX-15 标识。同文件其他门禁均带符号码（如 `PROJECT_WRITE_FORBIDDEN_IN_STATUS`、`NODE_DUTY_ROLE_FORBIDDEN`）。
  - `src/backend/app/modules/mp/evidence/media_controller.py:118-125,141-148` 与 `src/backend/app/modules/tenant/evidence/controller.py:74-81,97-104`：为附加 `Cache-Control: no-store` 而在路由内 `except CustomException` 自行构造 `ErrorResponse`，不再经过 `src/backend/app/core/exceptions.py:168-184` 的全局处理器，因而缺少其分级告警日志（非生产环境的 `data` 透出亦被省略）。
- **影响**：前端与后续出证接缝只能凭状态码 409 或文案"哈希不一致"识别篡改阻断，无法与"状态已被并发变更"等其他 409 区分；篡改事件已落审计表（`result="tampered"`），可追溯性不受影响。
- **最小修复建议**：在 `error_codes` 增加 EX-15 对应符号码并在两处阻断抛出时带上 `error_code`；路由内分支可补一条与全局处理器同级别的日志。非阻塞。

### 非编号观察项（不计为缺陷，供后续卡参考）

- `seal_media`（`media_service.py:689-797`）未拦截 `integrity_status == "tampered"` 的草稿。执行契约仅要求"预览与出证接缝必须拦截 tampered"，预览已硬拒（`:877-898`），故不构成偏差；固化前加一道拒绝成本很低，可随 B3-B 一并评估。
- `list_media`（`:669-687`）按项目全量返回、无分页，与既有 `list_project_nodes` 口径一致；单项目媒体量显著增长后再评估。
- `add_review` 推进节点 `lock_version` 时同步更新了节点 `updated_time/updated_id`（`project_node/service.py:548-557`），节点"最后更新"将反映最近一次批注；节点状态未变，测试已覆盖。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 对照 `DEC-004`（D-2 对象级留存/不上链、D-3 双 00 目录、D-4 24 字段与 UTC 毫秒、D-5 命名与防注入）、`DEC-005`（§二 2.2 角色门槛、§二 2.6 双端分工、§三 核心对象总账"已固化对象严禁覆写或静默删除"）与 `ADR-004`（§2.2 普通上传不执行 Legal Hold ON、§2.3 B304 与物理键解耦）。`src/backend/evidence_contract/`、`docs/07-contracts/`、`vendor/` 零改动（B6 `--check` PASS）。媒体服务只导入并调用 `evidence_contract` 的 `MediaEvidenceMeta`、命名函数、字典与留存计算，B304 由服务端生成并做反向一致校验（`media_service.py:336-421,535-570`）。后端应用代码已无 `put_object_legal_hold` / `put_object_retention` / `get_object_lock_configuration` 调用，媒体路径无远端删除，`lock_status` 仅写 `pending`；未发现 B3-B 导出或锁管理服务越界实现。 |
| 2. 模型、迁移与并发 | 通过 | 新迁移 `2026_12_24_0000_a9b0c1d2e3f4.py` 仅挂接既有唯一头 `f8a9b0c1d2e3`，未改旧迁移；`upgrade` 建表与索引、`downgrade` 删表对称；4 个外键均 `RESTRICT`，`upload_session_id` / `media_guid` / `object_key` 三项唯一约束齐备。本次以 AST 静态比对迁移与模型（含 Mixin）：48 列，列集合、类型、长度、可空性零差异；全部约束/索引名 ≤ 64 字符（最长 54），`upload_session` 外键采用短名 `fk_biz_evidence_media_upload_session`。并发：`seal` / `delete_draft` 对媒体行加 `FOR UPDATE` 并以 `status='draft'`（seal 另加 `attested_at IS NULL`）条件更新、校验 `rowcount`，B302 写入后不再变更；哈希核验的篡改标记与审计先提交再抛错（`:972-981`），不因异常回滚丢失；`create_draft` 以会话/GUID 双向预检加唯一约束兜底幂等。上传侧：过期租约重认领前复核临时文件存在性、大小、魔数与全文件 SHA256（`service.py:466-500`），临时文件仅在远端成功提交后删除（`:604-607`）。节点侧：`add_review` 与 `void_project_node` 通过节点 `lock_version` 条件更新串行化（`project_node/service.py:540-559`）。重置脚本保持默认 dry-run，20 步删除顺序满足外键依赖。 |
| 3. 权限域隔离与安全 | 通过 | 平台域与租户域：`_ensure_no_active_tenant_holder` 的占用查询置于 `cleared_tenant_context()`，平台高权角色码两侧统一 `strip().upper()`（`system/role/service.py:135-137,191-205`；`system/user/service.py:352-357`），未扩大跨租户数据返回。媒体可见性：`_view_scope` / `_scope_sql_condition` / `_media_visible`（`media_service.py:188-241`）实现 SZ、TENANT_OWNER、获 `project_manage` / `tenant_evidence_export` 的 TENANT_ADMIN 全量；SP 限绑定类别的清单媒体与本人提交的 00；SA 限本人清单媒体与本人应急演练；仅持 `project_member_assign` 的管理员无全量权。所有查询带 `tenant_id` / `project_id`，跨租户统一 404；00 场景 `综合督查` / `事故调查取证` 对 SA 返回 403。渠道守卫：草稿创建、seal、草稿删除及节点 `submit` / `rectify-close` 均 `Depends(require_mp_channel)`；只读列表/详情/预览/哈希核验不因 PC 渠道被拦；租户侧路由无任何上传、草稿、seal 入口。上传校验：扩展名白名单、ContentType 白名单、魔数、大小（`.mp4` 取视频上限，其余取照片上限，Schema 上限直接引用 `settings.EVIDENCE_VIDEO_MAX_SIZE`）与 SHA256 均保留。输出脱敏：媒体输出不含 `object_key` / `version_id` / `temp_path`，上传会话输出已移除物理键与 VersionId，预览仅返回短时预签名 URL 并带 `Cache-Control: no-store` 且写审计；项目 `director_mobile` 在列表与详情全部 6 条路径统一 `前3****后4`，空值保持空。新增差异中未发现硬编码密钥、调试日志或内网/库名泄露；审计 `detail` 不含秘密。 |
| 4. 双轨前端与原型边界 | 不涉及（附 1 项尾项） | 本次差异未触碰 `src/platform-web/`、`src/tenant-web/`、`src/mp-app/` 的任何已跟踪文件，无 UI 组件库跨端混用、无新增 UnoCSS 类名、未向协同仓回传生产代码或 `adapter.ts`。租户端现有代码未调用 `/tenant/audit-logs`（响应由列表改为分页结构不破坏现有消费方），PC 端无代码调用节点 `submit` / `rectify-close`。唯一跨界影响为 `TR-P2-01` 所述小程序端类型漂移。 |
| 5. 测试实证与洁净度 | 通过（附未覆盖声明） | 执行契约各 DoD 均有对应自动化测试（映射见 3.1），断言针对行为与边界：24 字段与物理键映射、迁移与元数据一致、B304 服务端生成与反向校验、文件名标识不一致硬拒、P 类视频解锁、00 三类角色矩阵与查阅范围、B011 跨租户唯一、跨租户越权、seal 不可变与 B302 冻结、EX-11、预览权限与 `no-store`、哈希篡改阻断且标记落库、时钟漂移与跨日、临时文件异常清理、过期租约四类损坏复核、默认 S3 源、SP 只读批注、工作台与列表谓词一致、批注/作废并发、五表盘点与删除顺序、审计分页与隔离、手机号脱敏、同版本 relock 零新增审计。本次扫描新增/变更文件未发现调试残留、`TODO` 或误混入的临时文件；新增测试文件无被跳过或空断言的用例。本次未实跑测试套件，实证边界见第 4 节。 |

### 3.1 执行契约 DoD 逐项映射

执行契约切片 A~D 共 22 条编号 DoD，另含切片 D 的 4 项要求与第 6 节集成验收；下表逐项对应，覆盖任务所指的 17 条 DoD 核对要求。

| DoD | 实现位置（相对 `src/backend/`） | 测试证据（`src/backend/tests/`） | 结论 |
| :--- | :--- | :--- | :---: |
| A1 模型与单头迁移 | `app/modules/mp/evidence/model.py`（`BizEvidenceMediaModel`）；`app/alembic/versions/2026_12_24_0000_a9b0c1d2e3f4.py` | `test_t0032_evidence_media.py`：模型契约、标识符长度、迁移与元数据一致并含升降级 | 通过 |
| A2 multipart 护栏 | `app/modules/mp/evidence/service.py:327,361-373,466-500,604-607`；`app/modules/task/storage/core/s3_adapter.py`（移除 Legal Hold ON）；`app/modules/task/storage/node/service.py`（仅启用的 S3 源/默认 S3 源） | `test_t0032_evidence_media.py`：大小配置、异常清理、魔数拒绝、租约复核；`test_evidence_upload.py`、`test_s3_evidence_upload.py` | 通过 |
| A3 媒体 API 与渠道守卫 | `app/modules/mp/evidence/media_controller.py`；`app/modules/tenant/evidence/{controller,service}.py`；`app/api/v1/routers.py` | `test_t0032_evidence_media.py::test_preview_hash_api_channel_guard_no_store_and_tamper_block` | 通过 |
| A4 00 提交与查阅 | `app/modules/mp/evidence/media_service.py:188-241,312-323,447-448` | `test_00_role_matrix_and_visibility_scope`、`test_non_00_visibility_by_node_scope_and_cross_tenant_isolation` | 通过 |
| A5 时钟漂移 | `app/modules/mp/evidence/media_service.py:92-95,510-533,661-672` | `test_clock_drift_over_five_minutes_allowed_saved_and_audited`、`test_clock_drift_cross_day_requires_over_limit_and_rejects_when_cross` | 通过 |
| A6 受控预览 | `app/modules/mp/evidence/media_service.py:871-926`；`s3_adapter.py`（按物理键 + VersionId 预签名） | 同 A3 用例（`no-store`、不含物理键、`tampered` 硬拒且不再签发 URL）、`test_preview_and_hash_require_visibility_permissions` | 通过 |
| A7 即时哈希 | `app/modules/mp/evidence/media_service.py:928-1012`；`s3_adapter.py`（流式读取） | 同 A3 用例（篡改后状态与审计落库、`sealed` 不变） | 通过 |
| A8 迁移边界 | 新迁移仅挂当前唯一头；未改旧迁移 | 门禁 `alembic_single_head` PASS；本次静态比对 | 通过 |
| A9 测试覆盖 | — | `test_t0032_evidence_media.py` 22 个测试函数（含 1 个四参数化用例） | 通过 |
| B1 SP 只读查看批注 | `app/modules/tenant/project_node/service.py:706-731` | `test_t0032_project_node_media.py::TestProjectNodeReviewReadGate` | 通过 |
| B2 唯一可见性谓词与工作台 | 同文件 `:277-354` | `TestProjectNodeWorkbench`（SP/SA/SZ/Owner 聚合与列表逐项一致、空项目完成率 0） | 通过 |
| B3 `submit` / `rectify-close` 渠道守卫 | `app/modules/tenant/project_node/controller.py:95,111` | `TestProjectNodeMpChannel` | 通过 |
| B4 媒体阻止空白作废 | 同 service `:592-618` | `TestProjectNodeMediaGuard` | 通过 |
| B5 批注与作废并发 | 同 service `:540-559` | `TestProjectNodeConcurrency` | 通过 |
| B6 测试覆盖 | — | `test_t0032_project_node_media.py` 共 7 个用例 | 通过 |
| C1 角色占用跨租户与角色码归一 | `app/modules/system/role/service.py`、`app/modules/system/user/service.py` | `test_t0032_b2_maintenance.py::TestRoleDomainIsolation` | 通过 |
| C2 审计分页与筛选 | `app/modules/tenant/member/{controller,service}.py` | `TestTenantAuditPagination` | 通过 |
| C3 `description` ≤ 300 | `app/modules/tenant/project/schema.py` | `TestProjectDescriptionAndDirectorMobile` | 通过 |
| C4 `director_mobile` 脱敏 | `app/modules/tenant/project/{schema,service}.py` | 同上（列表、详情、成员批量路径） | 通过 |
| C5 diff 错误文案 | `app/modules/tenant/node_ext/service.py` | `TestBaselineDiffAndRelockAudit` | 通过 |
| C6 同版本 relock 零新增审计 | 既有锁逻辑保留，仅补回归 | 同上 | 通过 |
| C7 测试覆盖 | — | `test_t0032_b2_maintenance.py` 共 5 个用例 | 通过 |
| D 数据治理 | `scripts/data_inventory.py`、`scripts/reset_test_data.py` | `test_data_inventory.py`、`test_reset_test_data.py` 共新增 6 个用例（2 + 4） | 通过 |
| 第 6 节 集成验收 | `evidence_contract/`、RULE-03、协同仓、冻结目录零改动（`git status` 核对）；门禁全绿 | 见第 4 节实证边界 | 通过 |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

1. `python3 scripts/tech_self_check.py --base origin/main`
   - 退出码 `0`；5 项原始摘要见第 1 节，最终 `result=PASS (exit=0)`。
2. 迁移与模型 AST 静态比对（`python3 -B`，仅以 `ast` 读取新迁移、`evidence/model.py` 与 `core/base_model.py`，不导入应用、不连接数据库、不写入字节码）
   - 模型列 48、迁移列 48；仅存在于一侧的列：无；类型/长度/可空性不一致：无；迁移未声明 `server_default`，与模型仅使用 Python 端默认值一致。
   - 新表约束与索引名长度：最长 `fk_biz_evidence_media_project_node_id_biz_project_node`（54），全部 ≤ 64。
3. 只读差异与范围核对（`git status --short`、`git diff --stat origin/main`、`git diff origin/main -- <path>`、`git check-ignore`、协同仓 `git status --short`）
   - `docs/02-prd`、`docs/06-collaboration`、`docs/01-review-reports`、`docs/99-session-handoff`、`docs/04-baseline-data`、`src/backend/evidence_contract`、`vendor`、`docs/07-contracts` 均无变更；协同仓工作树洁净；`src/platform-web`、`src/tenant-web`、`src/mp-app` 无已跟踪文件变更。
   - 后端应用代码检索 `put_object_legal_hold|put_object_retention|LegalHold|get_object_lock_configuration`：仅剩模型与旧迁移中的 `legal_hold_status` 字段定义；`mp/evidence`、`tenant/evidence` 下无 `delete_object` 调用。
   - 新增行检索硬编码口令/密钥特征：无命中；新增文件检索调试残留：无（`scripts/` 命中的 `print` 为既有 CLI 输出）。
4. 源码静态追踪
   - 逐一阅读 `media_service.py`、两个控制器、`service.py` 上传全流程、`s3_adapter.py`、`project_node/service.py` 相关段落及 3 个新测试文件与 8 个受影响既有测试的差异；追踪跨界值的消费侧：审计 `event_type`（最长 20 字符，列宽 32）与 `result`（最长 8 字符，列宽 16）新取值无后端按值分派的消费点，亦无前端标签映射；上传会话移除字段的消费侧见 `TR-P2-01`。

### 4.2 主代理提供的实证（本次未复跑，仅供核对）

- 分组回归：`test_t0032_evidence_media.py` 161 passed、节点切片 38 passed、B2 切片 37 passed；最终媒体修复后 25 passed。
- SQLite 针对上一头的升级/降级往返与 `compare_metadata=0`；真实 MySQL 8.0.46 `wdgc_supervision_test` 同流程 `compare_metadata=0`。
- 曾发现并修复 MySQL 外键名超 64 字符问题，改用 `fk_biz_evidence_media_upload_session`（本次静态核对确认该名已落地，长度 36）。

### 4.3 本次未实跑 / 未覆盖范围

- **未运行任何 pytest 用例**（含 3 个新测试文件与受影响的既有测试），上述用例计数与通过结论均来自主代理；第 3.1 节"测试证据"列为对测试代码的静态阅读结论。
- **未执行 Alembic 升级/降级、`compare_metadata` 或任何数据库写操作**（SQLite 与真实 MySQL 均未复跑）；MySQL 方言下的索引字节长度、JSON 路径筛选（`json_extract` 作用于 `TEXT` 列）与 `FOR UPDATE` 行锁行为仅为静态判断。
- **未连接真实 S3/ROS**：预签名 URL、流式哈希读取与 `upload_evidence` 的真实远端行为未验证（现有测试使用替身适配器）。
- **未运行前端构建、微信开发者工具或真机**；小程序端类型漂移（`TR-P2-01`）为源码静态核对，未以类型检查器验证。
- 未读取 `docs/99-session-handoff/expert/`、`docs/02-prd/`、`docs/06-collaboration/` 及各归档目录、协同仓 `reference-materials/` 与 `reviews/*/_archive/`；未读取任何环境文件内容或凭据。
- 空白 SQLite 跑全历史迁移受旧 `example_demo` 缺表问题阻断，属既有问题，本次未复核亦不建议由本卡处理。

## 5. 提交与送审结论

- **可进入提交**：是。门禁全绿、无 P0/P1；提交前须确认 3 个未跟踪 `.env*` 文件不被纳入。
- **须随提交登记的尾项**：`TR-P2-01`（小程序端上传会话类型与 PoC 页同步，属计划缺口）；`TR-P2-02`、`TR-P2-03` 可在后续卡顺手处理。
- **送审边界**：本报告仅为技术侧内部自检；`lock_status=pending` 表示媒体对象当前不具备生产防删闭环，该闭环由 T-0028 承接，不得据本卡宣称已具备。正式合入前仍须第三方专家独立评审。
