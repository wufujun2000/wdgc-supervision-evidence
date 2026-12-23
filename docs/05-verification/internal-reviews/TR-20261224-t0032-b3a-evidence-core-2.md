# 提审前技术自审报告（TR-20261224-t0032-b3a-evidence-core-2）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支/提交 `fec5f67`（`fec5f672864a58d7e5f98b59f0e5875b2229b1e0`，对比基线 `origin/main@fec5f67`）｜**协同仓基线水位**：`a71f8cd`（`a71f8cd3b4c3bee5ea5460cc3590092417f93dbe`，`main`）

> - **报告性质**：同日第二轮复审，对象是首轮报告 `TR-20261224-t0032-b3a-evidence-core.md` 中 3 项 P2 的修复结果。首轮报告保持原样，未覆盖、未改写。
> - **变更形态**：分支头与基线仍为同一提交，全部待审内容为工作树未提交变更——已跟踪文件 33 个（`+1210 / -249`，首轮为 25 个），未跟踪新增 9 个源码/迁移/测试文件（迁移 1、`mp/evidence` 2、`tenant/evidence/` 3、测试 3）。按文件修改时间比对，首轮报告落盘（01:06:17）之后被改动的恰好是修复涉及的 12 个文件：小程序端 6 个（`src/mp-app/src/api/module_evidence/index.ts`、`utils/evidenceUpload.ts`、`utils/evidenceCapture.ts`、`subPages/evidence-poc/index.vue` 及 2 个测试）与后端 6 个（`common/error_codes.py`、`mp/evidence/media_service.py`、`mp/evidence/media_controller.py`、`tenant/evidence/controller.py`、`tests/test_error_code_single_source.py`、`tests/test_t0032_evidence_media.py`）；模型与迁移的最后修改时间早于首轮报告，本轮未变。修改时间仅作旁证，结论以实际差异与源码为准。
> - **审查者立场**：未参与编码的独立只读复审会话。所有结论来自本次真实 `git diff`、源码阅读与本次实跑输出；主代理提供的实证单列于第 4.2 节，不冒充本次实跑。
> - **对照口径**：协同仓 `DEC-004`、`DEC-005`、`baseline/domain-rules/04` §3.3、`STATUS.md`（水位与首轮一致）；工程仓 `ADR-004`、`docs/07-contracts/prd-v3-ch6-evidence-contract.md`；冻结 PRD 快照 `tmp/t0032-prd-v1.1.md`（异常编号表 `EX-15` 行，`:691`）；执行契约 `local://t0032-execution-plan.md`。
> - **非目标护栏**：本报告不建议本卡修改 `evidence_contract/` 或 RULE-03、不做 B3-B 导出、不替代 T-0028 独立锁服务。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review`
- **裁定理由**：本次实跑确定性门禁退出码 `0`，5 项检查无 `FAIL`（1 项 `WARN` 为用户既有未跟踪环境文件提醒，非本卡引入）。首轮 3 项 P2 经逐项对照实际差异、源码与测试代码均已关闭，未发现修复引入的新问题；本轮无 P0/P1/P2，也无须随本卡登记的 Zero-Drop 尾项。修复未触碰模型、迁移、`evidence_contract/`、`docs/07-contracts/`、`vendor/` 与协同仓。裁定依据是本次静态核对加主代理提供的测试实证；测试套件、前端类型检查与真机验证均非本次实跑，边界见第 4 节。

- **确定性门禁脚本（`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: a9b0c1d2e3f4 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 36 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`；脚本最终 `[tech_self_check] result=PASS (exit=0)` |

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **P0**：无。
- **P1**：无。
- **P2**：无。

### 2.1 首轮 3 项 P2 的关闭核对

| 首轮编号 | 结论 | 关闭证据 |
| :--- | :---: | :--- |
| TR-P2-01 小程序端仍消费已移除的上传会话字段 | 已关闭 | 小程序端类型、结果、摘要、PoC 页与测试均已删除这两个字段，检索零残留（详见 2.1.1） |
| TR-P2-02 媒体服务在提交后访问 ORM 属性 | 已关闭 | 3 处均改为提交前构造输出或保存标量，并新增 `expire_on_commit=True` 回归用例（详见 2.1.2） |
| TR-P2-03 篡改阻断缺机器可读错误码且本地异常分支缺告警 | 已关闭 | 新增 `EX-15` 符号码，4 条路由的错误响应统一 `no-store` 并记录告警（详见 2.1.3） |

#### 2.1.1 [TR-P2-01] 小程序端残留 `remote_key` / `remote_version_id`

- **位置与实证**：
  - `src/mp-app/src/api/module_evidence/index.ts`：`EvidenceMultipartSession` 已无这两个字段，保留 `session_id`、`status`、`legal_hold_status` 等（`:27`）。
  - `src/mp-app/src/utils/evidenceUpload.ts:25-28`：`EvidenceUploadResult` 仅含 `sessionId`、`legalHoldStatus`；`toUploadResult`（`:275-280`）不再读取这两个字段。
  - `src/mp-app/src/utils/evidenceCapture.ts:98-102`：实测摘要的 `upload` 仅含 `legalHoldStatus`。
  - `src/mp-app/src/subPages/evidence-poc/index.vue:179,323-331`：完成提示改为"上传完成，已获取上传会话信息"；结果区改显示"会话 ID"，`Legal Hold` 行改为有值时才显示。
  - 在 `src/mp-app/src` 检索 `remote_key|remote_version_id|remoteKey|remoteVersionId|对象键|VersionId`：零命中。
  - 后端 `EvidenceUploadSessionOutSchema`（`src/backend/app/modules/mp/evidence/schema.py`）同样不含物理键与 VersionId，两端类型已一致。
- **测试**：`evidenceUpload.test.ts` 的夹具与 3 处结果断言改为精确匹配 `{ sessionId, legalHoldStatus }`；`evidencePocSummary.test.ts` 新增 `expect(summary.upload).toEqual({ legalHoldStatus: 'ON' })`。
- **范围说明**：这 6 个小程序文件不在执行契约切片 A~D 的允许写入范围内，属于首轮尾项经主代理授权后的定向修复；改动仅限删除字段、调整文案与对应测试。

#### 2.1.2 [TR-P2-02] 提交后访问 ORM 属性

- **位置与实证**（`src/backend/app/modules/mp/evidence/media_service.py`）：
  - `create_draft`：`:666-668` 先构造 `out` 再 `commit()`，返回 `out`。
  - `delete_draft`：`:846-848` 提交前构造 `EvidenceMediaDraftDeleteOutSchema(id=media.id, deleted=True)`。
  - `verify_media_hash`：`:937-939` 在任何提交前保存 `media.id`、`project_id`、`sha256` 标量，`:1013-1020` 提交前构造输出。
  - 全文件在 `commit()` 之后不再读取 ORM 属性：跨日拒绝与两处篡改拒绝均为"审计落库 → commit → raise"（`:531`、`:894`、`:981`）；预览成功路径提交后只返回非 ORM 对象（`:928-930`）；`seal_media` 维持提交后 `refresh`（`:796-798`）。
  - 调用链上没有中途提交：`write_identity_audit` 只做 `add` 加 `flush`，`has_any_permission` 与 `StorageNodeService.get_active_source_for_evidence` 均不提交，不会在服务执行中途触发属性过期。
- **测试**：`src/backend/tests/test_t0032_evidence_media.py:1175-1197` 新增 `test_commit_outputs_do_not_touch_expired_orm_attributes`，用 `monkeypatch` 把 `settings.EXPIRE_ON_COMMIT` 与会话工厂 `async_db_session.kw["expire_on_commit"]` 同时置为 `True`（与既有 `test_tenant_adr001.py::test_expire_on_commit_config_safe` 同一手法），依次走通草稿创建、草稿软删、哈希核验三条路径并断言输出字段。按修复前的代码，这三处都会在提交后读取已过期属性，该用例会失败，属于有效回归。

#### 2.1.3 [TR-P2-03] 篡改阻断缺机器可读错误码且本地异常分支缺告警日志

- **位置与实证**：
  - `src/backend/app/common/error_codes.py:42`：新增 `EVIDENCE_INTEGRITY_MISMATCH = "EX-15"`，写法与既有 `CAPTURE_CHANNEL_FORBIDDEN = "EX-11"`（`:40`）一致。
  - `media_service.py:893-899`（预览遇 `tampered`）与 `:982-986`（即时哈希不一致）抛出 `409` 并携带该 `error_code`；提示文案与冻结 PRD `EX-15` 行的标准文案一致。
  - `src/backend/app/modules/mp/evidence/media_controller.py:41-56,138-140,155-157` 与 `src/backend/app/modules/tenant/evidence/controller.py:35-50,94-96,111-113`：4 条 preview 与 hash-verify 路由在路由内捕获 `CustomException` 后统一经 `_no_store_error` 输出，用 `logger.warning` 记录 `media_id`、状态码、错误码与文案，响应沿用异常派生的状态码并附加 `Cache-Control: no-store`。日志与响应均不含预签名 URL、`object_key`、`version_id`。
  - `src/backend/tests/test_error_code_single_source.py:32,52-54`：静态护栏新增一条精确放行规则 `status_code=exc.status_code`；硬编码状态码与 `CustomException(status_code=...)` 仍会被拦截。
- **测试**：`test_t0032_evidence_media.py:1231-1357` 的接口用例配合新增的日志捕获夹具（`:196-207`），断言 4 条路由的错误响应均带 `no-store`、篡改响应为 `409` 加 `EX-15` 且不再签发预览 URL、告警恰为 2 条 `code=409 / error_code=EX-15` 与 2 条 `code=404`，并且不含物理键、VersionId 与 `https://`。
- **与全局处理器的差异**：本地分支固定记录 `warning`（全局处理器对 5xx 记录 `error`），且不透出非生产环境的 `data`。远端读取或签发异常产生的 `502` 在抛出前已由 `logger.exception` 记录带堆栈的错误（`media_service.py:908`、`:946`）；这些路径上的异常均未携带 `data`，没有信息丢失。仅 `:912-913` 的"预签名 URL 为空"分支只有这一条 `warning`，见 2.2 第 3 项。

### 2.2 非编号观察项（不计为缺陷，不阻塞送审）

1. **提交时须排除 4 个而不是 3 个未跟踪 `.env` 文件**。工作区实际有 4 个未跟踪 `.env` 文件，门禁只提醒了其中 3 个。`src/platform-web/.env` 被 `.gitignore:29` 的 `!/src/platform-web/.env` 显式放行，同时又在门禁白名单内，因此整目录 `git add` 会把它一并纳入且没有任何提醒。该文件修改时间为 2026-11-16，属用户既有本地文件，非本卡引入；本次未读取其内容。提交时应按显式路径暂存。
2. **范围说明**：首轮把 TR-P2-01 定性为计划缺口并建议"本卡不扩大范围"；主代理选择在本卡内关闭它，因此本次差异比执行契约多出 6 个小程序文件。改动内容与后端契约一致，提审材料中应如实说明这一范围变化。
3. **路由内告警可按状态码分级**：两处 `_no_store_error` 的实现完全相同，且不区分状态码一律记 `warning`。后续可合并为一个公共辅助函数，并对 5xx 记录 `error`，与全局处理器保持一致。
4. **护栏测试的模块级说明略有滞后**：`tests/test_error_code_single_source.py` 文件头仍写"除 `core/exceptions.py` 外，`app/` 下不得再出现 `status_code=` 传参"，而护栏现已放行 `status_code=exc.status_code`；函数说明与行内注释已更新。
5. **首轮 3 项非编号观察项维持原判**，均不要求本卡处理：`seal_media` 不拦截 `integrity_status == "tampered"` 的草稿（执行契约只要求预览与出证接缝拦截）；`list_media` 无分页（与既有节点列表口径一致）；`add_review` 推进 `lock_version` 时同步更新节点的更新时间与更新人。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | B6 `--check` 与 `vendor/` 零改动本次实跑通过；`git status` 显示 `src/backend/evidence_contract/`、`docs/07-contracts/`、`vendor/` 与冻结目录无变更，协同仓工作树洁净（水位 `a71f8cd` 未变）。后端应用代码检索 `put_object_legal_hold`、`put_object_retention`、`get_object_lock_configuration` 零命中。`EX-15` 只在 `app/common/error_codes.py` 新增一个符号，未改 SSOT 契约；其语义（核验不一致即标记篡改、阻断并写审计）与冻结 PRD `EX-15` 行及 `baseline/domain-rules/04` §3.3 第 3 条一致。 |
| 2. 模型、迁移与并发 | 通过 | 模型与迁移本轮未变。本次 AST 静态比对：模型 48 列对迁移 48 列，列集合、类型、长度、可空性零差异（仅主键 `id` 在 Mixin 中未显式写 `nullable`，语义等价）；模型 `index=True` 的 10 个索引在迁移中齐备；约束与索引名最长 54 字符；`upgrade` 建表与 `downgrade` 删表对称；门禁单头校验通过。首轮对 `FOR UPDATE`、条件更新与 `rowcount` 校验的结论，经本次复读 `media_service.py` 全文维持不变。 |
| 3. 权限域隔离与安全 | 通过 | 复读 `media_service.py` 全文与两个控制器：写入口（草稿创建、seal、草稿删除、节点 `submit` 与 `rectify-close`）仍使用 `Depends(require_mp_channel)`；只读入口按租户、项目、角色的可见性谓词过滤，跨租户统一返回 404；公开输出不含 `object_key`、`version_id`、`temp_path`，小程序端类型已同步移除这两个字段。新增的本地异常日志只记录 `media_id`、状态码、错误码与固定文案。`preview` 为 GET，不在默认操作日志记录方法内，短时预签名 URL 不会写入操作日志；`hash-verify` 响应不含 URL。新增差异中未发现硬编码密钥或调试残留。 |
| 4. 双轨前端与原型边界 | 通过 | 本轮差异首次涉及 `src/mp-app/`：6 个文件均为删除两个已废弃字段、调整 PoC 页文案与对应测试，未新增样式类名或组件，未触碰 `adapter.ts`、`src/platform-web/`、`src/tenant-web/`，未向协同仓回传任何文件。 |
| 5. 测试实证与洁净度 | 通过（附未覆盖声明） | 三项修复均有针对性回归：`expire_on_commit=True` 下三条路径的输出用例、`EX-15` 与 `no-store` 及告警日志断言、护栏放行规则；小程序端测试夹具与断言同步更新。3 个新增测试文件均无跳过标记。新增与变更源码检索调试残留无命中。测试套件本次未实跑，边界见第 4 节。 |

首轮报告 3.1 节的执行契约 DoD 映射不受本轮修复影响；A3、A7 两项在原有测试之外补充了 `EX-15`、`no-store` 与告警日志断言，A9 的测试函数数由 22 增至 23。

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

1. `python3 scripts/tech_self_check.py --base origin/main`
   - 退出码 `0`；脚本头部 `changed=47`；5 项原始摘要见第 1 节，最终 `result=PASS (exit=0)`。
2. 只读差异与范围核对（`git rev-parse`、`git status --short`、`git diff --stat origin/main`、`git diff origin/main -- <path>`、协同仓 `git status --short`、文件修改时间比对）
   - 工程仓分支 `feature/T-0032-b3a-evidence-core`，头提交与 `origin/main` 同为 `fec5f67`；协同仓 `main@a71f8cd`，工作树洁净。
   - 已跟踪变更 33 个文件（`+1210 / -249`）；未跟踪的源码、迁移与测试文件 9 个，另有 4 个未跟踪 `.env` 文件与首轮报告。
   - 首轮报告落盘之后被修改的文件恰为 2.1 节涉及的 12 个。
3. 迁移与模型 AST 静态比对（`python3 -B`，只用 `ast` 读取新迁移、`evidence/model.py` 与 `core/base_model.py`，不导入应用、不连接数据库、不写入字节码）
   - 模型列 48、迁移列 48；只存在于一侧的列：无；类型、长度、可空性不一致：除主键 `id` 的显式 `nullable` 写法外无差异。
   - 模型 `index=True` 对应的 10 个索引在迁移中全部存在；约束与索引名共 20 个，最长 54 字符；`downgrade` 存在且为删表。
4. 检索
   - `src/mp-app/src` 检索两个已移除字段的驼峰与下划线写法及"对象键""VersionId"：零命中。
   - `src/backend/app` 检索 Legal Hold、Retention、对象锁配置调用：零命中。
   - `EVIDENCE_INTEGRITY_MISMATCH` 与 `EX-15` 的使用点：`error_codes.py:42`，`media_service.py:898`、`:985`，测试 `:1319`、`:1331`、`:1350`。
   - 小程序端对 `error_code` 的消费只有透传（`src/mp-app/src/http/adapters/alova.ts:211-215`），没有按错误码分派的分支，新增 `EX-15` 不存在被静默丢弃的消费点。
   - 新增与变更源码检索调试残留：无命中。
5. 源码静态追踪
   - 完整阅读 `media_service.py`、`media_controller.py`、`tenant/evidence/controller.py`、`tenant/evidence/service.py`、新迁移、`core/exceptions.py`，以及 `error_codes.py`、`schema.py`、上传服务、系统角色与用户、存储适配器与存储源、租户成员审计、项目、节点、数据治理脚本的差异。
   - 阅读 `test_error_code_single_source.py` 全文，以及 `test_t0032_evidence_media.py` 中新增回归用例与接口用例的改动段落和 `warning_messages` 夹具；核对 `write_identity_audit`、`has_any_permission`、`db_getter`、会话工厂与 `OperationLogRoute` 的记录方法配置。

### 4.2 主代理提供的实证（本次未复跑，仅供核对）

- 后端媒体与错误码测试组 40 passed；前端 4 个文件 31 tests passed，`vue-tsc` 与 `eslint` 退出码均为 0。
- 门禁通过，36 个变更 Python 文件 Ruff 通过，Alembic 单头与 B6 通过，3 个 `.env` 提醒。这几项本次已亲自复跑，结果一致。
- 真实 MySQL 8.0.46 与 SQLite 的迁移往返 `compare_metadata=0` 已在模型最后一次变更之后通过；本轮无模型或迁移变更，未复跑。

### 4.3 本次未实跑 / 未覆盖范围

- **未运行任何 pytest 用例**，包括新增的 `expire_on_commit` 回归、`EX-15` 与 `no-store` 接口用例、护栏测试及受影响的既有测试；2.1 节的"测试"结论来自对测试代码的静态阅读，通过与否以主代理实证为准。
- **未运行前端 vitest、vue-tsc 或 eslint**。小程序端类型一致性仅通过检索确认无残留引用。
- **未执行 Alembic 升级或降级、`compare_metadata` 或任何数据库写操作**，未连接真实 MySQL。
- **未连接真实 S3 或 ROS**：预签名 URL、流式哈希读取与上传的真实远端行为未验证。
- **未运行微信开发者工具或真机**：PoC 页"会话 ID"展示、`Legal Hold` 行按需显示与完成提示文案的改动未做视觉验证。
- 未重新阅读首轮之后未改动的其余测试文件，对它们的静态结论沿用首轮报告。
- 未读取 `docs/99-session-handoff/expert/`、`docs/02-prd/`、`docs/06-collaboration/` 及各归档目录、协同仓 `reference-materials/` 与 `reviews/*/_archive/`；未读取任何环境文件内容或凭据。

## 5. 提交与送审结论

- **可进入提交**：是。门禁无失败项；提交时须把 4 个未跟踪 `.env` 文件全部排除在外（见 2.2 第 1 项）。
- **须随提交登记的尾项**：无。首轮 3 项 P2 均已在本轮关闭，无遗留 P0、P1、P2，无 Zero-Drop 尾项。
- **送审边界**：本报告仅为技术侧内部自检；`lock_status=pending` 表示媒体对象当前不具备生产防删闭环，该闭环由 T-0028 承接，不得据本卡宣称已具备。正式合入前仍须第三方专家独立评审。
