# `T-0032` B3-A 证据媒体核心返修独立复验报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0032`**（`P0-阻塞主线`，`record_id: reczz28p2sXz0LKE`） |
| 复验对象 | 工程仓分支 **`origin/feature/T-0032-b3a-evidence-core`**（返修 HEAD **`27f9cfce63de00588ba370deaa630435d0463fc6`** / `27f9cfc`，在初审提交 `26af94d` 上增量 3 提交：`d6d514e` / `e32e1b7` / `27f9cfc`，增量 `12` 个文件、`+844 / -84` 行；对比 `origin/main@d13d83b`） |
| 前序报告与依据 | ① 首轮专家独立复核报告 [`E-review-t0032-b3a-evidence-core-2026-12-25.md`](./E-review-t0032-b3a-evidence-core-2026-12-25.md)（`main@d13d83b`，`Request Changes`：2 P0 / 1 P1 / 1 组 3 项 P2）；<br>② 技术团队返修两轮独立内审 `docs/05-verification/internal-reviews/TR-20261225-t0032-b3a-evidence-core-remediation.md` 与 `TR-20261225-t0032-b3a-evidence-core-remediation-2.md`（均裁定 `Ready for Expert Review`）；<br>③ 协同仓权威基线（`DEC-004`/`DEC-005`/`RULE-01 v1.2`/`RULE-03`）、工程仓 `ADR-004`；<br>④ **2026-12-25 项目负责人确认拍板放行口径**。 |
| 复验方式与透明边界 | 全程严格只读，未修改任何业务代码、迁移脚本、测试代码、前端代码或协同仓文件：<br>1. 逐行审阅 `26af94d..27f9cfc` 全部 10 个源码与测试变更文件及 2 份返修内审报告，验证 `26af94d` 为直接祖先（增量提交、未重写历史）；<br>2. 在本机执行独立 Python AST 19 份 Alembic 迁移单头核验、B6 契约与协同仓 `RULE-03` 逐字节 SHA256 比对、禁改区/对象锁/删除/重复辅助函数/`skip` 静态扫描，以及 `git merge-tree --write-tree origin/main 27f9cfc` 无冲突预演；<br>3. 如实标注环境边界：本机无 `src/backend/.venv`（缺 `sqlalchemy`/`alembic`/`pydantic`/`pytest`/`fastapi`/`boto3`/`pymysql`/`ruff`）及运行中 MySQL/Redis/ROS 凭据，未本地复跑 `pytest`、`tech_self_check.py` 与真实 MySQL 查询（详见第三节）。 |
| **最终裁定** | **`Approve` —— 0 Blocker / 0 P1 / 0 P2（零遗留直放，无 Zero-Drop 挂载）**<br>正式放行 `origin/feature/T-0032-b3a-evidence-core @ 27f9cfc` 合入 `main`；交由 `技术团队` 完成合入、合入后烟雾门禁与协同仓 `STATUS.md` 水位刷新后转 `待确认关闭 / 项目负责人` 验收关单。 |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：技术团队已按首轮意见在原分支上做了干净的增量返修，此前查出的 2 处硬伤、1 处节点状态边界和 3 处改动面内小细节已**全部清零**，并补齐了对应的自动化测试、真实 MySQL `json_valid` 验证与两轮干净内审。现在“提交固化”只允许原拍摄创建人操作且会拦住已篡改草稿，不再穿透“专监/监理员仅看本人记录”隔离；转存云端中断且超时不再回访的孤儿临时文件可被安全自动清理；已闭环节点和别人的待整改节点也不能再被挂接新照片；同时未改动公共数据契约、未改迁移、未混入环境文件，且与当前主线零合并冲突。**本次复验零遗留，正式按 `Approve` 放行合入主分支，无需任何 Zero-Drop 延期挂载。**
- **【精准口径与锚点（给 Agent / 开发看）】**：复验对象 `origin/feature/T-0032-b3a-evidence-core @ 27f9cfce63de00588ba370deaa630435d0463fc6`（`26af94d` 为直接祖先，`YES_INCREMENTAL`，3 提交 `d6d514e`/`e32e1b7`/`27f9cfc`，12 文件 `+844 / -84`；`git merge-tree --write-tree origin/main 27f9cfc` 返回 `0`，零冲突）。首轮报告 `E-review-t0032-b3a-evidence-core-2026-12-25.md`（`d13d83b`）全部 4 项（`T-0032-E-P0-01`、`T-0032-E-P0-02`、`T-0032-E-P1-01`、`T-0032-E-P2-01` 全部 3 子项）均已 **CLOSED**，未引入新缺陷或回归，全分支禁改区与安全基线全部 PASS。裁定 **`Approve`**（0 Blocker / 0 P1 / 0 P2，无 Zero-Drop 挂载）。

---

## 二、首轮问题逐项闭环独立实证表（4/4 CLOSED）

| 首轮编号 | 级别 | 状态 | 独立核验代码与测试实证（`26af94d..27f9cfc`） |
| :--- | :---: | :---: | :--- |
| **`[T-0032-E-P0-01]`**<br>`seal_media` 归属校验与防穿透 | P0 | **CLOSED** | • [`media_service.py:747-758`](../../src/backend/app/modules/mp/evidence/media_service.py) 在进入 `if media.status == "sealed":` 前新增 `if media.created_id != user_id: raise self._error("仅媒体草稿创建人可执行提交固化", RET.FORBIDDEN)`，阻断 `SP2`/`SZ` 对 `SP1` `00_非清单`、`SA2` 对 `SA1` 清单/`00` 的越权固化与元数据回显；同步拦截 `integrity_status == "tampered"` 返回 `409 error_codes.EVIDENCE_INTEGRITY_MISMATCH`（`EX-15`，`e32e1b7` 已修正提示文案去除未落审计的不实表述）；<br>• `media_service.py:828-830` 将 `refresh`＋`model_validate` 前移至 `commit()` 之前，兼容 `EXPIRE_ON_COMMIT=True`；<br>• [`test_t0032_evidence_media.py`](../../src/backend/tests/test_t0032_evidence_media.py) 新增 `test_seal_non_creator_forbidden_without_metadata_or_state_change` 与 `test_seal_tampered_draft_returns_ex15_without_state_change`（并同步调整既有 `sz` 非创建人预期至 `403`），完整覆盖 `draft`/`sealed` 越权 `403`、零元数据泄露、原创建人幂等 `200` 及篡改 `409 EX-15`。 |
| **`[T-0032-E-P0-02]`**<br>`remote_uploading` 孤儿临时文件回收 | P0 | **CLOSED** | • [`mp/evidence/service.py:296-355`](../../src/backend/app/modules/mp/evidence/service.py) `_cleanup_expired` 纳入 `status == "remote_uploading"` 且同时满足 `expires_at <= now` 与 `(remote_started_at IS NULL OR remote_started_at <= now - REMOTE_UPLOAD_LEASE)` 的候选会话；更新条件带 `id + lock_version + status == "remote_uploading" + finalization_token`（含 `None` 安全分支）CAS 置 `expired`，仅 `rowcount == 1` 时 `_unlink(temp_path)`；<br>• [`test_evidence_upload.py`](../../src/backend/tests/test_evidence_upload.py) 新增 `test_cleanup_reclaims_remote_uploading_after_expiry_and_lease`，覆盖“过期且租约超时被回收”“过期但租约活跃保留”“租约超时但未过 `expires_at` 保留”三场景。 |
| **`[T-0032-E-P1-01]`**<br>节点终态与 `pending_rectify` 跨 `SA` 限制 | P1 | **CLOSED** | • [`media_service.py:291-310`](../../src/backend/app/modules/mp/evidence/media_service.py) 新增 `_enforce_node_media_gate`，于 `create_draft`（`:486`）与 `seal_media`（`:745`）同步调用：拒绝 `closed_normal`/`closed_rectified`（`409`），并在 `pending_rectify` 下拦截非原留证人 `SA`（`403 error_codes.NODE_DUTY_ROLE_FORBIDDEN`）；<br>• `test_t0032_evidence_media.py` 新增 `test_node_media_rejects_closed_node_on_draft_and_seal` 与 `test_pending_rectify_sa_scope_on_draft_and_seal`，覆盖两终态拒绝及 `SA2` 拒、`SA1`/`SP`/`SZ` 放行。 |
| **`[T-0032-E-P2-01]`**<br>三项改动面内随行项 | P2 × 3 | **CLOSED** | 1. **公共 `no-store` 与日志分级**：新增 [`mp/evidence/response.py`](../../src/backend/app/modules/mp/evidence/response.py)（`no_store_json`/`no_store_error`，`exc.status_code >= 500` 记 `logger.error`、其余记 `logger.warning`，`:38` `status_code=exc.status_code` 符合错误码单源护栏），两控制器旧私有实现已清零（`[OLD_NO_STORE] NONE`）；新增 `test_no_store_helper_api_log_levels_and_error_fields` 覆盖 `404/409/500/502/503/200`；<br>2. **MySQL `json_valid` 守卫**：[`tenant/member/service.py:467-470`](../../src/backend/app/modules/tenant/member/service.py) 在 MySQL 分支增加 `func.json_valid(detail) == 1`（SQLite/PostgreSQL 不变）；新增 `TestAuditProjectConditionDialects` 校验 SQL 编译，技术侧已实测真实 MySQL `8.0.46` 只读 `SELECT` 通过；<br>3. **`create()` 提交失败清理**：[`mp/evidence/service.py:400-409`](../../src/backend/app/modules/mp/evidence/service.py) 与 [`controller.py:31-33`](../../src/backend/app/modules/mp/evidence/controller.py) 将 `db.commit()` 移入 `create()` 的 `try/except: _unlink(temp_path)` 兜底（先构造响应再提交）；新增 `test_create_commit_failure_unlinks_temp_file`。 |

*设计备注（非缺陷、不阻塞）：`seal_media` 严格限制仅创建人可固化（无 `SZ` 例外），而既有 `delete_draft` 仍允许本项目 `SZ` 移除他人草稿，二者语义一致无冲突（与首轮专家指定方案相符）。*

---

## 三、全分支基线复核与透明实证边界

| 验证项 | 验证主体与方式 | 结果与客观边界 |
| :--- | :--- | :--- |
| **增量历史与无冲突合入预演** | **专家亲自实跑（Git）** | `26af94d` 为 `27f9cfc` 直接祖先（`YES_INCREMENTAL`，3 提交未重写历史）；`git merge-tree --write-tree origin/main 27f9cfc` 返回 `0`（树 `382dbdcdbbdd6937615288687a1e60f08fabfdeb`，零冲突）。 |
| **禁改区、敏感文件与安全红线扫描** | **专家亲自实跑（`git diff` / `git grep`）** | `fec5f67..27f9cfc` 全分支 **`ZERO_FORBIDDEN_PATHS`**（`evidence_contract/`、`docs/07-contracts/`、`vendor/`、冻结目录、`docs/01-review-reports/`、`docs/99-session-handoff/` 与 `.env*` 零触碰）；后端 `app/` 零对象锁调用（`[LOCK_CALLS] NONE`）；媒体模块零 `delete_object`；旧 `_no_store_*` 零残留；`test_t0032_*` 零 `skip`/`xfail`；`status_code=` 仅见 `response.py:38`（`status_code=exc.status_code`）。 |
| **Alembic 19 份迁移单头与 B6 / `RULE-03` 校验** | **专家亲自实跑（AST / SHA256）** | 19 份迁移唯一单头 **`a9b0c1d2e3f4`**（`missing_parents=[]`，返修未改动模型或迁移）；B6 生成物与协同仓 `RULE-03` 正文 SHA256 逐字节一致（`03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`）。 |
| **`pytest` / `tech_self_check.py` / 真实 MySQL 实跑** | **受本机环境限制未复跑（采信技术实证）** | 本机无 `src/backend/.venv`（缺 `sqlalchemy`/`alembic`/`pydantic`/`pytest`/`fastapi`/`boto3`/`pymysql`/`ruff`）与本地 MySQL/Redis/ROS 凭据。采信技术团队返修实证：6 个受影响后端测试文件 `98 passed` ＋ 提示修订专项 `1 passed`、真实 MySQL `8.0.46` `json_valid` 只读 `SELECT` 通过、`python3 scripts/tech_self_check.py --base origin/main` 最终 `PASS`（exit `0`）及两轮独立内审 `TR-20261225-t0032-b3a-evidence-core-remediation{,-2}.md` `Ready for Expert Review`。 |
| **未覆盖外部边界（双方均未实跑）** | **诚实边界声明** | 真实雨云 ROS 端到端链路、生产凭证隔离与独立对象锁服务（继续由 **`T-0028`** 承接，本卡 `lock_status=pending` 未冒充生产防删闭环）、微信小程序真机视觉与 B3-B 法定台账/归档 ZIP 导出不在本卡实测范围。 |

---

## 四、合入与关单交接要求

1. **合入 `main` 与合入后验证**：请技术团队将 **`origin/feature/T-0032-b3a-evidence-core @ 27f9cfc`** 合入工程仓 `main`，合入后补跑 **`python3 scripts/tech_self_check.py --base origin/main`**（及核心烟雾回归测试）确认通过并推送 `origin/main`（切勿纳入未跟踪 `.env*` 文件）。
2. **刷新协同仓 `STATUS.md`**：请技术团队顺手刷新协同仓 `STATUS.md`，记录 `T-0032` 合入后的工程仓新 `main` 水位与 Alembic 单头 **`a9b0c1d2e3f4`**（提醒先 `git pull --rebase` 同步协同仓最新 `origin/main`）。
3. **看板回填与申请关单**：请在飞书看板 **`T-0032`** 回填最终工程仓合并 Commit 与协同仓 `STATUS.md` Commit 后，将卡片转为 **`待确认关闭 / 项目负责人`** 验收关单（本轮 **0 遗留、无 Zero-Drop 挂载**）。
4. **红线声明**：本报告仅写入工程仓专家白名单路径（`docs/01-review-reports/`），未修改任何业务/迁移/测试/前端代码，未触碰 `vendor/`、历史冻结目录、`docs/99-session-handoff/tech/` 或协同仓文件。
