# 提审前技术自审报告（TR-20261226-t0036-b3b-compliance-and-pre-fe-apis-3）

> **权威边界声明**：本报告为**技术团队内部提审前三次只读复审报告（面向专家退回返修）**，仅用于技术侧返修闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支 `feat/t0036-b3b-compliance-and-pre-fe-apis` 提交 `9ccdbc9`（`9ccdbc9797ad0d0e38b45cf16a8ef7196288cc08`，对比基线 `main@d677c21` / `origin/main@1caf4ae`，分支累计 33 个文件 `+5630 / -61`；本次返修增量 `fbb034f..9ccdbc9` 为 4 个文件 `+332 / -53`）｜**协同仓基线水位**：`f9c6691`（工作区洁净）  
> **审查立场**：独立干净会话只读复审；除只追加新建本报告外，工程仓其余文件与协同仓零写入，未执行任何 `git add`/`commit`/`push` 或真实数据库写操作。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review`（**0 项 P0 / 0 项 P1 / 0 项 P2**；第三方专家独立复核报告 `1caf4ae:docs/01-review-reports/E-review-t0036-b3b-compliance-and-pre-fe-apis-2026-12-26.md` 所列阻塞项 `T-0036-E-P0-01` 与建议顺手收口项 `T-0036-E-P2-01` 均已逐项源码核验与实跑回归闭环；`T-0036-E-P2-02` 按 2026-12-26 负责人拍板不强求本次改动；具备转回第三方专家快速复验放行条件）
- **确定性门禁脚本**：
  - `python3 scripts/tech_self_check.py --base main`：退出码 `0`（`changed=37`：33 个相对 `main` 提交变更文件 + 4 个工作区既有未跟踪 `.env*` 文件）
  - `python3 scripts/tech_self_check.py --base origin/main`（对齐专家 `1caf4ae §五.2` 要求，基线 `origin/main@1caf4ae`）：退出码 `0`（`changed=37`）

| 检查项 | 状态 | 实跑摘要（`--base main` 与 `--base origin/main` 一致） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: b0c1d2e3f4a5 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 31 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`（均为工作区既有未跟踪文件，未进入 `9ccdbc9` 提交） |

## 2. 专家复核问题返修逐项复核与本轮分级问题清单

### 2.1 专家复核（`1caf4ae`）问题闭环复核

| 专家编号 | 级别与处置要求 | 返修位置与源码实证 | 复核结论 |
| :---: | :--- | :--- | :---: |
| `T-0036-E-P0-01` | **Blocker / P0**（必改：落实 `max(actual_completion_date, 项目最后一条已固化证据 B302 日期) + 3/5 年` 防倒填兜底与对抗单测） | 1. `src/backend/app/modules/tenant/compliance/helpers.py:204-209,212-277,328-346`：新增 `attested_to_cn_date`（将 UTC 存证时间含 SQLite naive 读回统一转为东八区日期）；`evaluate_media_retention` 新增可选参数 `project_last_attested_date`，按 `base_date = max([d for d in (completion_date, project_last_attested_date, media_attested_cn_date) if d is not None])` 计算 `retain_until = add_years_safe(base_date, retention_years)`，并在倒填触发时输出“按竣工日期与项目末次存证日期取较晚值起算”阻断提示；<br>2. `src/backend/app/modules/tenant/compliance/service.py:240-254,277-282,388-396,454-462,933-942,1022-1028`：新增项目级 `_load_project_last_attested_date`（聚合 `tenant_id`、`project_id`、`status in ("sealed", "disposed")`、`is_deleted=False`、`attested_at IS NOT NULL` 的最新 `attested_at` 并转东八区日期），并在 `search_evidence`、`trace_evidence`、`list_retention_status`、`execute_controlled_disposal` 全路径传入（`excel_builder.py:443` 仅消费 `ret.retention_class`，不受起算日影响；销毁记录 `retention_expires_at` 同步落盘兜底后到期日）；<br>3. `src/backend/tests/test_t0036_b3b_compliance_and_pre_fe.py:892-1019,1140-1178`：实测“今日固化证据＋倒填竣工日期（4 年前与 `2020-01-01`）”均返回 `retained_locked`、`disposable=False` 与 `409 EX-16`（含“末次存证”提示）；“竣工改 6 年前但末次存证仍在 4 年前”对 03 验收 P 类仍拦 `409 EX-16`；同步回拨 `attested_at` 满 3/5 年后正例受控销毁 `201` 通过 | **已闭环** |
| `T-0036-E-P2-01` | **Low / P2**（建议返修顺手收口：归档下载异常禁缓存、包哈希空值 fail-closed、单件下载提交异常清临时文件） | 1. `src/backend/app/modules/tenant/compliance/controller.py:35-43,196-200,285-291`：新增 `_no_store_error(exc)`（复用 `ErrorResponse` 与 `exc.status_code`/`exc.error_code` 并附加 `Cache-Control: no-store`），同时保护 `download_archive_job_controller` 与 `download_disposal_attachment_controller`；<br>2. `src/backend/app/modules/tenant/compliance/service.py:73-81,722-736`：`prepare_archive_job_download` 在 `not job.package_sha256` 时直接 fail-closed 抛 `409 EVIDENCE_INTEGRITY_MISMATCH`，并通过 `await asyncio.to_thread(_compute_file_sha256, pkg)` 将大文件 SHA256 计算移出事件循环；<br>3. `src/backend/app/modules/tenant/compliance/service.py:882-907`：`prepare_single_media_download` 将 DB 更新、审计写入与 `await self.db.commit()` 包裹 `try ... except Exception: tmp_path.unlink(missing_ok=True); raise`；<br>4. `src/backend/tests/test_t0036_b3b_compliance_and_pre_fe.py:1206-1296`：实测篡改阻断归档下载与空 `package_sha256=""` 任务均返 `409 EX-15` + `Cache-Control: no-store`，模拟 `db.commit()` 抛 `RuntimeError` 时 `SINGLE_DOWNLOAD_TEMP_ROOT` 零残留 | **已闭环** |
| `T-0036-E-P2-02` | **Low / P2**（2026-12-26 负责人拍板：不强求本次改动，留待大数据量阶段按需优化） | 维持 `search_evidence` 既有实现，未扩大返修范围 | **不强求（按拍板延后）** |

### 2.2 本轮新增分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **本轮新增问题**：**无**（0 P0 / 0 P1 / 0 P2）。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 动态核对协同仓 `f9c6691`（`DEC-003`/`DEC-004`/`DEC-005` 含 `§六`、`RULE-01`/`RULE-03`/`RULE-04`、`STATUS.md`）、工程仓 `ADR-004`、`docs/07-contracts/prd-v3-ch6-evidence-contract.md` 与 `T-0028` DoD #7：防倒填留存基线严格对齐 `max(actual_completion_date, 项目最后一条已固化证据 B302 日期) + 3/5 年`，不改变 API 契约字段（`actual_completion_date` 保留原值，`retain_until_date`/`retention_expires_at` 体现兜底到期日）；B6 契约生成物与协同仓 `RULE-03` 逐字节 `SHA256` 一致（`03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`）；`compliance/` 全目录零 `delete_object`/`put_object_legal_hold`/`put_object_retention`/`BypassGovernanceRetention`/`legal_hold` 调用；零触碰 `evidence_contract/` 与 `vendor/` |
| 2. 模型、迁移与并发 | 通过 | 本次返修 `fbb034f..9ccdbc9` 零表结构与迁移改动；Alembic 保持唯一单头 `b0c1d2e3f4a5`（父 `a9b0c1d2e3f4`），本次实跑内存 SQLite `compare_metadata` 零差异（`DIFF: []`）、`downgrade()` 对称清表（`REMAINING_AFTER_DOWNGRADE: []`）、新标识符全部 ≤ 64 字符（`TOO_LONG_IDENTIFIERS: []`）；`git merge-tree --write-tree origin/main HEAD` 零冲突；`execute_controlled_disposal` 保持 `with_for_update()` 与原子条件更新及落盘异常清理 |
| 3. 权限域隔离与安全 | 通过 | `_load_project_last_attested_date` 严格按 `(tenant_id, project_id)` 隔离并仅计 `sealed`/`disposed` 未软删记录，且项目级留存起算基准不受调用方 `SP`/`SA` 分类裁剪影响；归档包下载与销毁审批单下载异常均通过 `_no_store_error` 返回 `Cache-Control: no-store` 且不外泄 `exc.data`；归档包下载缺 `package_sha256` 严格 fail-closed（`409 EX-15`）并在工作线程计算大文件哈希；单件下载 `db.commit()` 失败自动清理私有临时文件；原有跨租户隔离、审批单有界读取与魔数校验、路径 containment 边界、密码复核脱敏与 Excel 公式防注入回归均保持全绿 |
| 4. 双轨前端与原型边界 | 不涉及 | `git diff --name-status main...9ccdbc9` 核实全分支 33 个变更文件全部位于 `docs/05-verification/internal-reviews/`、`scripts/` 与 `src/backend/`，未触碰 `src/platform-web/`、`src/mp-app/`、`src/tenant-web/` 及协同仓（`f9c6691` 工作区洁净） |
| 5. 测试实证与洁净度 | 通过 | 9 组受影响后端与迁移测试实跑 **152 passed, 0 failed**（含 `T-0036-E-P0-01` 多场景倒填对抗与 `T-0036-E-P2-01` 3 项防护回归）；`tech_self_check.py` 相对 `main` 与 `origin/main` 均 exit `0`，Ruff 31 文件零告警；`compliance/` 全目录零 `print`/`breakpoint`/`pdb`/`TODO`/`FIXME` 调试残留；提交内零 `.env*` 或临时文件混入 |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本次亲自实跑命令与结果

- `python3 scripts/tech_self_check.py --base main`：退出码 `0`（`PASS`；Alembic 单头 `b0c1d2e3f4a5`、B6 契约 `--check` 一致、31 个变更 Python 文件 Ruff 通过、`vendor/` 洁净；3 项工作区既有未跟踪 `.env*` `WARN`）。
- `python3 scripts/tech_self_check.py --base origin/main`：退出码 `0`（`PASS`；5 项结果同上，`changed=37`）。
- `git merge-tree --write-tree origin/main HEAD`：退出码 `0`（输出树对象 `6a5d7282092aaf0e18395218dbc6a1583e2a85ec`，与 `origin/main@1caf4ae` 零合并冲突）。
- `cd src/backend && .venv/bin/pytest -v tests/test_t0036_b3b_compliance_and_pre_fe.py tests/test_t0009_tech_debt_and_relock.py`：退出码 `0`（`14 passed, 2 warnings in 90.98s`）。
- `cd src/backend && .venv/bin/pytest -q tests/test_migrations.py tests/test_data_inventory.py tests/test_reset_test_data.py tests/test_stage2_dec005_readiness.py tests/test_t0032_project_node_media.py`：退出码 `0`（`98 passed, 1 warning in 83.97s`）。
- `cd src/backend && .venv/bin/pytest -q tests/test_t0032_evidence_media.py tests/test_t0019_b2_backend_precursor.py`：退出码 `0`（`40 passed, 3 warnings in 61.51s`）。
- 内存 SQLite 迁移元数据比对、`downgrade` 对称性、标识符 `≤ 64` 字符及 B6 契约 ↔ 协同仓 `RULE-03` 逐字节 `SHA256` 校验：退出码 `0`（`TABLES_UP: ['biz_evidence_archive_job', 'biz_evidence_disposal_record']`、`DIFF: []`、`TOO_LONG_IDENTIFIERS: []`、`REMAINING_AFTER_DOWNGRADE: []`、`B6_RULE03_MATCH: True`，SHA256 均为 `03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`）。
- 只读 Git 与静态核对：`git rev-parse HEAD main origin/main 1caf4ae fbb034f`、`git show --stat 9ccdbc9`、`git diff --name-status main...9ccdbc9`、`git status --short`、协同仓 `git -C ../wdgc-supervision-evidence-collab rev-parse --short HEAD`（`f9c6691`）与 `status --short`（空）、`compliance/` 全目录禁调云锁/删除及调试残留正则扫描（均 0 命中）。

### 4.2 本次未实跑 / 未覆盖范围

- 未连接本地真实 MySQL 8.0（`127.0.0.1:3307` `wdgc_supervision_test`）执行 `alembic upgrade head` / `downgrade` 往返与 MySQL 并发回归（严格遵守只读自审禁写库红线，仅执行 SQLite 测试与内存 `compare_metadata`）。
- 未执行真实雨云 ROS S3 远端对象的流式下载、篡改拦截与异步 ZIP 打包端到端联调（`test_t0036_b3b_compliance_and_pre_fe.py` 使用内存 monkeypatch `S3StorageAdapter`）。
- 未运行除上述 9 个受影响/迁移测试文件之外的全量后端测试套件。
- 未涉及 `platform-web` / `tenant-web` / `mp-app` 前端构建、浏览器走查、微信开发者工具及真机验证（本次分支不含前端改动）。
