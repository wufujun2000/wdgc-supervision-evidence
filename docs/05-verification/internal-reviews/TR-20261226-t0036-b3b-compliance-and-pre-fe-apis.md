# 提审前技术自审报告（TR-20261226-t0036-b3b-compliance-and-pre-fe-apis）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支 `feat/t0036-b3b-compliance-and-pre-fe-apis` 提交 `d7d3f94`（`d7d3f94d6c22783eaa1a2df545b4325764c62ff8`，对比基线 `main@d677c21` / `origin/main@d677c21`，增量 31 个文件 `+4970 / -60`）｜**协同仓基线水位**：`f9c6691`（干净工作区）
> **审查立场**：独立干净会话只读执行；除只追加新建本报告外，全仓及协同仓零写入，未执行任何 `git add`/`commit`/`push` 或真实库写操作。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready with Minor Comments`（建议先修复 3 项 `TR-P1` 后再正式向第三方专家送审）
- **裁定理由**：确定性硬门禁脚本全项通过（退出码 `0`，无 `FAIL`），Alembic 单头 `b0c1d2e3f4a5` 与 ORM 模型 `compare_metadata` 零漂移，B6 契约零漂移，`vendor/` 零改动；9 组受影响后端与迁移测试实跑共 **151 passed, 0 failed**；四维检索、5-Sheet 法定履约表（18/9/9/12/11 列与公式防注入）、异步归档 ZIP（B304 六段目录、`99_竣工归档总索引/` 双总表与 `hazardClosedCount` 按节点去重）、四档留存＋风险节点全量永久保底、受控逻辑销毁（零云端删除/解锁、密码复核防泄漏）以及双端前置 3 接口核心逻辑均对齐 `DEC-003`/`DEC-004`/`DEC-005`/`RULE-01`/`RULE-03`/`RULE-04`/`ADR-004`。发现 **0 项 P0**、**3 项 P1**（已标 `tampered` 媒体在归档与单件下载中缺少前置阻断、审批单上传无界 `.read()` 内存风险、`test_t0009` 乐观锁断言因齐件注入顺位后移而被屏蔽）与 **3 项 P2** 优化备注。
- **确定性门禁脚本**：`python3 scripts/tech_self_check.py --base main`，退出码 `0`（`changed=35`：31 个提交变更文件 + 4 个工作区既有未跟踪 `.env*` 文件）

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: b0c1d2e3f4a5 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: .../docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 31 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`（均为工作区既有未跟踪文件，未进入 `d7d3f94` 提交） |

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **P0**：无。

### [TR-P1-01] 已标 `integrity_status == "tampered"` 的证据未被异步归档打包与单件合规下载前置阻断，存在状态矛盾与出证旁路
- **位置与实证**：
  - `src/backend/app/modules/tenant/compliance/archive_worker.py:240-292` 与 `src/backend/app/modules/tenant/compliance/excel_builder.py:453,480`：异步打包仅在本次拉流重算 `computed != media.sha256.lower()` 时阻断。若某证据在库中已被先前核验标记为 `integrity_status == "tampered"`，而本次远端对象字节恢复一致，则 `:282-292` 虽以 `BizEvidenceMediaModel.integrity_status != "tampered"` 保留了库内 `"tampered"` 不可逆状态，却仍将该对象加入 `staged_files` 并把任务置为 `completed`（`tampered_count=0`），随后 `build_archive_index_data` 因判断 `m.integrity_status == "tampered"` 会在已完成出证包 Excel 中写入 `"篡改异常阻断"` 与 `异常阻断数=1`，导致任务状态与索引表自相矛盾、且已标篡改对象进入合规出证包。
  - `src/backend/app/modules/tenant/compliance/service.py:735-824`（`prepare_single_media_download`）：与 `src/backend/app/modules/mp/evidence/media_service.py:753`（`seal_media`）及 `:918`（`preview_media`）前置拦截 `media.integrity_status == "tampered"` 返回 `409 EX-15` 不同，单件合规下载未前置拦截已标 `"tampered"` 对象，且 `:816-824` 同样保留 `integrity_status != "tampered"`，允许对已标篡改记录返回 `200` 下载。
- **违反口径**：`DEC-005 §三 6`、`RULE-04 §3.3`、PRD `§5.7.3 [BR-43]` 与 `EX-15`（一经检出标记「篡改失效证据」，必须持续阻断进入合规出证与受控下载）。
- **最小修复建议**：① 在 `archive_worker.py` 遍历 `media_list` 时前置检查 `if media.integrity_status == "tampered":`，直接记入 `tampered_details`（阻断为 `blocked_tampered`）且不写入 `staged_files`；② 在 `prepare_single_media_download` 校验 `status == "sealed"` 之后、发起远端拉流之前前置检查 `if media.integrity_status == "tampered":`，记录高危安全审计并抛 `409 EX-15`；③ 补齐对应单测覆盖。

### [TR-P1-02] 销毁审批单附件上传采用无界 `approval_file.read()` 读入内存，超出 10 MiB 限额前存在内存放大风险
- **位置与实证**：`src/backend/app/modules/tenant/compliance/controller.py:230` 直接执行 `payload = await approval_file.read()`，随后才在 `src/backend/app/modules/tenant/compliance/helpers.py:345` 校验 `len(payload) > APPROVAL_MAX_BYTES`（10 MiB）。大请求体在校验触发前会被全量载入工作进程内存。
- **违反口径**：上传体积限额与内存防护边界（对齐 `app/core/router_class.py:64` `_read_bounded_request_body` 的有界读取原则）。
- **最小修复建议**：从 `.helpers` 导入 `APPROVAL_MAX_BYTES`，将 `controller.py:230` 改为 `payload = await approval_file.read(APPROVAL_MAX_BYTES + 1)`，配合既有 `len(payload) > APPROVAL_MAX_BYTES` 校验实现有界拦截，并补充超 10 MiB 拒绝单测。

### [TR-P1-03] `test_t0009_tech_debt_and_relock.py` 齐件测试数据注入晚于过期版本断言，导致 `rectify-close` 乐观锁回归实际被缺件拦截屏蔽
- **位置与实证**：`src/backend/tests/test_t0009_tech_debt_and_relock.py:140-150` 与 `src/backend/app/modules/tenant/project_node/service.py:594-615`。`rectify_close_project_node` 在 `:595` 先执行 `_require_rectify_close_evidence_complete`（缺件返 `409 RECTIFY_EVIDENCE_INCOMPLETE`），再在 `:605-614` 执行 `lock_version == expected_version` 乐观锁更新。本次变更将 `seed_rectify_close_media(nid)` 放在 `:147`（`stale_rect` 断言之后），导致 `:141-146` 原本测试过期 `expected_lock_version=0` 并发冲突的用例实际在齐件校验即返回 `409`，未真正触达乐观锁分支。
- **违反口径**：维度 5 测试实证有效性要求（兼容适配既有回归时不得静默削弱原有并发乐观锁覆盖）。
- **最小修复建议**：将 `test_t0009_tech_debt_and_relock.py:147-149` 的 `seed_rectify_close_media(nid)` 移至 `:140`（`stale_rect` 调用之前），并补充断言 `stale_rect.json().get("error_code") != error_codes.RECTIFY_EVIDENCE_INCOMPLETE`。

### [TR-P2-01] 私有归档包与审批单附件下载缺少目录边界（containment）校验，且销毁落盘异常可能遗留孤儿文件
- **位置与实证**：
  - `src/backend/app/modules/tenant/compliance/service.py:677`（`pkg = Path(job.package_path)`）与 `:1133`（`att_path = Path(record.attachment_storage_path)`）仅检查 `.is_file()`，未核验 `.resolve().is_relative_to(ARCHIVE_STORAGE_ROOT.resolve())` / `DISPOSAL_APPROVAL_ROOT.resolve()`；
  - `src/backend/app/modules/tenant/compliance/service.py:985-1065`：审批单附件于 `:985` 落盘，但仅在 `:1012`（`res.rowcount != 1`）清理；若后续 `self.db.flush()` 或 `commit()` 抛异常（如唯一约束 `IntegrityError` 或审计异常），磁盘附件未清理且 `IntegrityError` 未转换为 `409`。
- **违反口径**：纵深防御与事务-文件一致性最佳实践。
- **最小修复建议**：两处下载前增加 `.resolve().is_relative_to(...)` 目录 containment 校验；将 `execute_controlled_disposal` 落盘后的 DB 写入包裹 `try ... except Exception:`，异常时 `att_path.unlink(missing_ok=True)`，并将 `IntegrityError` 转为 `409`。

### [TR-P2-02] T-0036 新增路由在专项回归中缺少跨租户隔离与部分异常边界显式用例
- **位置与实证**：`src/backend/tests/test_t0036_b3b_compliance_and_pre_fe.py` 仅构造单一租户 `env`。静态审查确认所有新增查询均带 `tenant_id == tenant_id` 过滤，但尚未在新增路由（`compliance/*`、`/evidence/media/{id}/download`、`node-catalog`、`rectify-info`）上补充租户 B 跨租户越权返回 `404/403` 的端到端用例，亦未覆盖 `PATCH /rectify-info` 在 `筹备中/已停工/已竣工` 项目态的 `409` 拒绝及审批单魔数伪造/超限拒绝用例。
- **违反口径**：维度 5 边界测试完备性建议。
- **最小修复建议**：在 `test_t0036_b3b_compliance_and_pre_fe.py` 补充跨租户越权、非在监态 `rectify-info` 拦截及审批单附件魔数/超限用例。

### [TR-P2-03] 留存满期日期依赖服务器本地 `date.today()` 且 `trace_evidence` 单据号过滤注释与回退逻辑略有偏差
- **位置与实证**：
  - `src/backend/app/modules/tenant/compliance/helpers.py:204` 使用 `date.today()`；若容器部署时区为 `UTC`，东八区 00:00~08:00 期间满期日判定会滞后 1 天；建议统一使用 `datetime.now(_CN_TZ).date()`（对齐 `excel_builder.py:30`）。
  - `src/backend/app/modules/tenant/compliance/service.py:398-402`：注释声明“单据号精确段匹配过滤，防止 A.0.3 误命中 A.0.30”，但 `if exact_hits: items = exact_hits` 在库中仅存在 `A.0.30`、无 `A.0.3` 时仍会回退返回 `A.0.30`；建议按业务预期统一注释或直接采用 `items = exact_hits`。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 严格对齐 `DEC-003`/`DEC-004`/`DEC-005`/`RULE-03`/`RULE-04`/`ADR-004`：5 张法定履约表精确 18/9/9/12/11 列＋10 项表头（不改建项表）、类别仅 `01~11`、表 4 标明暂停令须 `SZ` 签发；`99_竣工归档总索引/` 双总表与 `hazardClosedCount` 按 `project_node_id` 去重落地；四档留存与 `DEC-005 §六` 风险节点（`has_defect=true`）全量永久保底准确；未触碰 `evidence_contract/` 与 `vendor/`，B6 契约 `--check` 通过；销毁仅作业务层逻辑脱敏留台账，未触碰任何云端对象锁或物理删除（`cloud_lock_handoff_status="pending_t0028"`） |
| 2. 模型、迁移与并发 | 通过（附 P2-01） | Alembic 单头 `b0c1d2e3f4a5`（父 `a9b0c1d2e3f4`），`upgrade`/`downgrade` 对称，全部表/索引/外键/唯一约束标识符均 ≤ 64 字符，外键统一 `ondelete="RESTRICT"`，内存 SQLite `compare_metadata` 零差异；`PATCH /rectify-info` 与受控销毁均带条件更新/乐观锁；`data_inventory.py` 与 `reset_test_data.py` 完整纳入 2 张新表（22 步子→父删序，SQLite `PRAGMA foreign_keys=ON` 实跑通过）且不读取内部路径与审批人姓名；仅 `execute_controlled_disposal` 磁盘落盘后 DB 异常存在孤儿文件优化点（`TR-P2-01`） |
| 3. 权限域隔离与安全 | 有问题（P1-01/02、P2-01） | 平台/租户域隔离与角色裁剪符合 `RULE-01` 与 PRD 表 `3-6B`（仅持 `project_member_assign` 管理员返 `403`、`SA` 禁导出法定表与单件下载、`SZ`/`SP`/`SA` 禁执行销毁、非项目成员禁查 `node-catalog`、`SA` 仅看本人与 `SA` 门槛）；密码复核接入账号级 5 错锁 15 分钟且经 `OperationLogRoute` 脱敏实测零明文泄漏；Excel 全量单元格经 `sanitize_excel_cell` 防公式注入、响应含 `Cache-Control: no-store` 与 RFC 5987 `Content-Disposition`；待修 `TR-P1-01`（已标 `tampered` 前置阻断缺口）与 `TR-P1-02`（审批单无界读取） |
| 4. 双轨前端与原型边界 | 不涉及 | `git show --stat d7d3f94` 核实 31 个变更文件全部位于 `scripts/` 与 `src/backend/`，未改动 `src/platform-web/`、`src/mp-app/`、`src/tenant-web/` 及协同仓 |
| 5. 测试实证与洁净度 | 有问题（P1-03、P2-02） | 9 组实跑测试全部通过（`151 passed, 0 failed`），Ruff 31 文件零告警，提交内无 `.env*`/临时文件/调试残留；但 `test_t0009_tech_debt_and_relock.py:140-150` 的齐件注入顺位导致既有乐观锁断言被屏蔽（`TR-P1-03`），且新增端点尚缺跨租户显式用例（`TR-P2-02`） |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

- `python3 scripts/tech_self_check.py --base main`：退出码 `0`（`PASS`；Alembic 单头 `b0c1d2e3f4a5`、B6 `--check` 一致、31 个 Python 文件 Ruff 通过、`vendor/` 洁净；3 项既有未跟踪 `.env*` `WARN`）。
- `cd src/backend && .venv/bin/pytest -v tests/test_t0036_b3b_compliance_and_pre_fe.py`：退出码 `0`（`5 passed, 1 warning in 72.16s`）。
- `cd src/backend && .venv/bin/pytest -q tests/test_migrations.py tests/test_data_inventory.py tests/test_reset_test_data.py tests/test_stage2_dec005_readiness.py tests/test_t0032_project_node_media.py`：退出码 `0`（`98 passed, 1 warning in 102.60s`）。
- `cd src/backend && .venv/bin/pytest -q tests/test_t0032_evidence_media.py tests/test_t0009_tech_debt_and_relock.py tests/test_t0019_b2_backend_precursor.py`：退出码 `0`（`48 passed, 4 warnings in 102.86s`）。
- 内存 SQLite 迁移元数据比对（`alembic.autogenerate.compare_metadata` 对比 `2026_12_26_1000_b0c1d2e3f4a5.py:upgrade()` 与 `MappedBase.metadata` 中 `biz_evidence_archive_job`/`biz_evidence_disposal_record` 两表）：退出码 `0`（`DIFF: []`）。
- 只读 Git 与工作区核对：`git rev-parse HEAD/main/origin/main`、`git show --stat d7d3f94`、`git status --short`、协同仓 `git -C ../wdgc-supervision-evidence-collab rev-parse --short HEAD`（`f9c6691`）。

### 4.2 本次未实跑 / 未覆盖范围

- 未连接本地真实 MySQL 8.0（`127.0.0.1:3307` `wdgc_supervision_test`）执行 `alembic upgrade head` / `downgrade` 往返与 MySQL 并发回归（本次遵循只读自审禁写库红线，仅运行 SQLite 测试与内存 `compare_metadata`）。
- 未执行真实雨云 ROS S3 远端对象的流式下载、篡改拦截与异步 ZIP 打包端到端联调（`test_t0036_b3b_compliance_and_pre_fe.py` 使用内存 monkeypatch `S3StorageAdapter`）。
- 未运行除上述 9 个受影响/迁移测试文件之外的全量后端测试套件。
- 未涉及 `platform-web` / `tenant-web` / `mp-app` 前端构建、浏览器走查、微信开发者工具及真机验证（本次提交不含前端改动）。
