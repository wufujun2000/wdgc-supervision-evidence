# 提审前技术自审报告（TR-20261226-t0036-b3b-compliance-and-pre-fe-apis-2）

> **权威边界声明**：本报告为**技术团队内部提审前二次只读复审报告**，仅用于技术侧返修闭环确认；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支 `feat/t0036-b3b-compliance-and-pre-fe-apis` 提交 `baf5ea6`（`baf5ea63e6b3d5aba00c0019d0db6b46ace800f4`，对比基线 `main@d677c21` / `origin/main@d677c21`，累计 32 个文件 `+5284 / -61`；本次返修增量 `d7d3f94..baf5ea6` 为 7 个文件 `+398 / -85`）｜**协同仓基线水位**：`f9c6691`（工作区洁净）  
> **审查立场**：独立干净会话只读复审；除只追加新建本报告外，工程仓其余文件与协同仓零写入，未执行任何 `git add`/`commit`/`push` 或真实数据库写操作。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review`（**0 项 P0 / 0 项 P1 / 0 项 P2**；一审 [`TR-20261226-t0036-b3b-compliance-and-pre-fe-apis.md`](./TR-20261226-t0036-b3b-compliance-and-pre-fe-apis.md) 所列全部 3 项 `TR-P1` 与 3 项 `TR-P2` 均已逐项核验实证闭环，具备正式提请第三方专家独立评审条件）
- **确定性门禁脚本**：`python3 scripts/tech_self_check.py --base main`，退出码 `0`（`changed=36`：32 个相对 `main` 提交变更文件 + 4 个工作区既有未跟踪 `.env*` 文件）

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: b0c1d2e3f4a5 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 31 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`（均为工作区既有未跟踪文件，未进入 `baf5ea6` 提交） |

## 2. 一审问题返修逐项复核与本轮分级问题清单

### 2.1 一审问题闭环复核（6/6 已实证闭环）

| 一审编号 | 原问题摘要 | 返修位置与源码实证 | 复核结论 |
| :---: | :--- | :--- | :---: |
| `TR-P1-01` | 已标 `tampered` 证据未被归档打包与单件下载前置阻断 | `src/backend/app/modules/tenant/compliance/archive_worker.py:190-223` 遍历媒体时前置拦截 `media.integrity_status == "tampered"`，直接计入 `tampered_details`、写 `critical` 级 `evidence_tamper_alert` 审计并 `continue`（最终置任务 `blocked_tampered` 且不产 ZIP）；`src/backend/app/modules/tenant/compliance/service.py:742-767` 在 `prepare_single_media_download` 校验 `status == "sealed"` 后前置拦截 `tampered`，写高危审计并抛 `409 EX-15`（经 `tenant/evidence/controller.py:114-116` 返回 `Cache-Control: no-store`）；`test_t0036_remediation_guards_and_cross_tenant_isolation` 实测通过 | **已闭环** |
| `TR-P1-02` | 销毁审批单附件上传无界 `.read()` 内存风险 | `src/backend/app/modules/tenant/compliance/controller.py:18,230` 导入 `APPROVAL_MAX_BYTES` 并改为有界读取 `payload = await approval_file.read(APPROVAL_MAX_BYTES + 1)`，配合 `helpers.py:345` `len(payload) > APPROVAL_MAX_BYTES` 校验；专项回归已实测超 10 MiB 附件返 `422` | **已闭环** |
| `TR-P1-03` | `test_t0009` 齐件注入晚于过期版本断言导致乐观锁分支被屏蔽 | `src/backend/tests/test_t0009_tech_debt_and_relock.py:140-150` 将 `seed_rectify_close_media(nid)` 移至 `stale_rect` 之前，并补充断言 `assert stale_rect.json().get("error_code") != error_codes.RECTIFY_EVIDENCE_INCOMPLETE`；实跑通过 | **已闭环** |
| `TR-P2-01` | 归档包/审批单下载缺目录 containment 校验、销毁落盘异常孤儿文件与 `IntegrityError` 处理 | `src/backend/app/modules/tenant/compliance/service.py:676-678` 与 `:1172-1174` 均已增加 `.resolve().is_relative_to(ARCHIVE_STORAGE_ROOT.resolve())` / `DISPOSAL_APPROVAL_ROOT.resolve()` 越界拒载（`403`）；`service.py:1021-1105` 将落盘后全部 DB 写入与 `commit()` 包裹 `try ... except IntegrityError / Exception:`，异常时 `rollback()` 并 `att_path.unlink(missing_ok=True)`，同时将 `IntegrityError` 转为 `409 EX-16` | **已闭环** |
| `TR-P2-02` | T-0036 新增路由缺少跨租户隔离、非在监态 `rectify-info` 及魔数/超限回归 | `src/backend/tests/test_t0036_b3b_compliance_and_pre_fe.py:972-1116` 新增 `test_t0036_remediation_guards_and_cross_tenant_isolation`，覆盖租户 B 跨租户访问 11 个新增路由一律 `403/404`、`PATCH /rectify-info` 在 `筹备中/已停工/已竣工` 态均返 `409 PROJECT_WRITE_FORBIDDEN_IN_STATUS`，以及伪造 PDF 魔数与超 10 MiB 附件均返 `422` | **已闭环** |
| `TR-P2-03` | 留存满期判定依赖本地 `date.today()`；`trace_evidence` 单据号过滤存在误命中回退 | `src/backend/app/modules/tenant/compliance/helpers.py:49,212` 统一为东八区 `_CN_TZ`（`datetime.now(_CN_TZ).date()`）；`src/backend/app/modules/tenant/compliance/service.py:425-428` 改为严格精确段匹配 `items = [it for it in items if any(d.lower() == ql for d in it.doc_nos)]`，专项回归验证仅存 `A.0.30` 时查 `A.0.3` 返回 `0` 条、查 `A.0.30` 返回 `1` 条 | **已闭环** |

### 2.2 本轮新增分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **本轮新增问题**：**无**（0 P0 / 0 P1 / 0 P2）。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 完整核对 `DEC-003`/`DEC-004`/`DEC-005`（含 `§六` 4 项齐件与风险节点全量永久保底）/`RULE-03`/`RULE-04`/`ADR-004`：5-Sheet 法定履约表精确 18/9/9/12/11 列＋10 项表头（不改建项表）、仅用 `01~11` 类别码、表 4 标明暂停令须 `SZ` 签发；`99_竣工归档总索引/` 双总表与 `hazardClosedCount` 按 `project_node_id` 去重；四档留存＋`has_defect=true` 全量永久保底准确；`compliance/` 全目录检索零 `delete_object`/`put_object_legal_hold`/`put_object_retention`/`BypassGovernanceRetention` 调用（`cloud_lock_handoff_status="pending_t0028"`）；未改 `evidence_contract/` 与 `vendor/`，B6 `--check` 零漂移 |
| 2. 模型、迁移与并发 | 通过 | Alembic 单头 `b0c1d2e3f4a5`（父 `a9b0c1d2e3f4`），内存 SQLite `compare_metadata` `DIFF: []`，`downgrade()` 实测清表 `REMAINING_AFTER_DOWNGRADE: []`，表/索引/约束标识符全 ≤ 64 字符，外键全 `ondelete="RESTRICT"`；`PATCH /rectify-info`、`rectify-close` 与受控销毁均具备条件乐观锁或 `with_for_update()`＋原子更新，销毁落盘异常已具备回滚与孤儿文件清理；`data_inventory.py` 与 `reset_test_data.py`（22 步子→父删序）纳入两新表且不抓取内部路径/审批人姓名 |
| 3. 权限域隔离与安全 | 通过 | 平台/租户域隔离及 `RULE-01`/表 `3-6B` 角色裁剪完备；11 个新增路由跨租户越权实测全返 `403/404`；预标 `tampered` 与实时拉流哈希不一致均持续阻断归档与单件下载（`409 EX-15` + `Cache-Control: no-store` + 高危审计）；审批单附件实行 `APPROVAL_MAX_BYTES + 1` 有界读取＋扩展名/MIME/魔数/10 MiB 校验；归档 ZIP 与审批单下载均具 `.resolve().is_relative_to(...)` 路径边界防穿越；密码复核接入账号级 5 错锁 15 分钟且经 `OperationLogRoute` 与审计表实测零明文泄漏；Excel 全量字符串经 `sanitize_excel_cell` 防公式注入 |
| 4. 双轨前端与原型边界 | 不涉及 | `git diff --stat main..baf5ea6` 核实 32 个变更文件全部位于 `docs/05-verification/internal-reviews/`、`scripts/` 与 `src/backend/`，未触碰 `src/platform-web/`、`src/mp-app/`、`src/tenant-web/` 及协同仓（协同仓 `f9c6691` 工作区洁净） |
| 5. 测试实证与洁净度 | 通过 | 9 组受影响后端与迁移测试实跑 **152 passed, 0 failed**；`test_t0009` 乐观锁断言已实证解除屏蔽；新增返修与跨租户回归覆盖全部关键安全与业务边界；Ruff 31 文件零告警；`compliance/` 目录无 `print`/`breakpoint`/`TODO`/`FIXME` 调试残留，提交内零 `.env*` 或临时文件混入 |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

- `python3 scripts/tech_self_check.py --base main`：退出码 `0`（`PASS`；Alembic 单头 `b0c1d2e3f4a5`、B6 契约 `--check` 一致、31 个 Python 文件 Ruff 通过、`vendor/` 洁净；3 项工作区既有未跟踪 `.env*` `WARN`）。
- `cd src/backend && .venv/bin/pytest -v tests/test_t0036_b3b_compliance_and_pre_fe.py tests/test_t0009_tech_debt_and_relock.py`：退出码 `0`（`14 passed, 2 warnings in 108.35s`，含 `test_t0036` 6 项与 `test_t0009` 8 项）。
- `cd src/backend && .venv/bin/pytest -q tests/test_migrations.py tests/test_data_inventory.py tests/test_reset_test_data.py tests/test_stage2_dec005_readiness.py tests/test_t0032_project_node_media.py`：退出码 `0`（`98 passed, 1 warning in 101.57s`）。
- `cd src/backend && .venv/bin/pytest -q tests/test_t0032_evidence_media.py tests/test_t0019_b2_backend_precursor.py`：退出码 `0`（`40 passed, 3 warnings in 84.43s`）。
- 内存 SQLite 迁移元数据比对与 `downgrade` 对称性及标识符 ≤64 字符核验（对比 `2026_12_26_1000_b0c1d2e3f4a5.py:upgrade()/downgrade()` 与 `MappedBase.metadata` 中 `biz_evidence_archive_job`/`biz_evidence_disposal_record` 两表）：退出码 `0`（`DIFF: []`、`REMAINING_AFTER_DOWNGRADE: []`、`IDENTIFIERS_OK`）。
- 只读 Git 与静态核对：`git rev-parse HEAD main origin/main`（`baf5ea6` / `d677c21` / `d677c21`）、`git diff --stat main..baf5ea6`、`git diff d7d3f94..baf5ea6`、`git status --short`、协同仓 `git -C ../wdgc-supervision-evidence-collab rev-parse --short HEAD`（`f9c6691`）与 `status --short`（空）。

### 4.2 本次未实跑 / 未覆盖范围

- 未连接本地真实 MySQL 8.0（`127.0.0.1:3307` `wdgc_supervision_test`）执行 `alembic upgrade head` / `downgrade` 往返与 MySQL 并发回归（严格遵守只读自审禁写库红线，仅执行 SQLite 测试与内存 `compare_metadata`）。
- 未执行真实雨云 ROS S3 远端对象的流式下载、篡改拦截与异步 ZIP 打包端到端联调（`test_t0036_b3b_compliance_and_pre_fe.py` 使用内存 monkeypatch `S3StorageAdapter`）。
- 未运行除上述 9 个受影响/迁移测试文件之外的全量后端测试套件。
- 未涉及 `platform-web` / `tenant-web` / `mp-app` 前端构建、浏览器走查、微信开发者工具及真机验证（本次分支不含前端改动）。
