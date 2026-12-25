# `T-0032` B3-A 证据媒体核心与 B2 遗留收口独立复核报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0032`**（`P0-阻塞主线`，`record_id: reczz28p2sXz0LKE`，拆自未关闭预备卡 `T-0015`） |
| 复核对象 | 工程仓分支 **`origin/feature/T-0032-b3a-evidence-core`**（送审 HEAD **`26af94d0f18dc6d8463893e8372686ce03cb8ae9`** / `26af94d`，对比基线 **`origin/main@fec5f672864a58d7e5f98b59f0e5875b2229b1e0`** / `fec5f67`，单提交 `44` 个文件、`+5852 / -251` 行） |
| 复核依据 | ① 飞书看板 `T-0032` DoD #1~#17；<br>② 技术团队内部两轮自审 `docs/05-verification/internal-reviews/TR-20261224-t0032-b3a-evidence-core.md` 与 `TR-20261224-t0032-b3a-evidence-core-2.md`（`Ready for Expert Review`）；<br>③ 协同仓权威基线：`DEC-004`、`DEC-005`、`RULE-01 v1.2`、`RULE-03`（`2026-12-18-adr004-v1`）、`STATUS.md`（`origin/main@503f48b`），PRD 冻结基线 `handoff/00-prd-v3.0-master-text-v1.1 @ 3ce2779`；<br>④ 工程仓 `docs/03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md`；<br>⑤ **2026-12-25 项目负责人确认拍板口径**。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、迁移脚本、测试代码、前端代码或协同仓文件：<br>1. 逐文件审阅 `fec5f67..26af94d` 全部 44 个变更文件（含模型、迁移、服务、控制器、数据治理脚本、6 个 `src/mp-app/` 同步文件及全部新增/修改测试源码）；<br>2. 在本机执行独立 Python AST 19 份迁移 DAG 解析与 48 列模型 ↔ 迁移逐项交叉比对、B6 契约生成物与协同仓 `RULE-03` 逐字节 SHA256 比对、对象锁/删除/禁改区全量静态扫描；<br>3. 如实标注环境边界：本机无 `src/backend/.venv`（缺 `sqlalchemy`/`alembic`/`pydantic`/`pytest`/`fastapi`/`boto3`/`pymysql`/`ruff`），无运行中 MySQL/Redis/ROS 凭据与微信开发者工具，未本地复跑 `scripts/tech_self_check.py`、`pytest`、双库迁移往返 `compare_metadata=0` 及前端 `vitest`/`vue-tsc`/`eslint`（详见第四节）。 |
| **最终裁定** | **`Request Changes` —— 2 Blocker（P0） / 1 Minor（P1） / 1 组 3 项 Low（P2）**<br>退回 `技术团队` 基于原分支 `feature/T-0032-b3a-evidence-core` 增量返修。**按 2026-12-25 项目负责人拍板：`E-P0-01`、`E-P0-02`（阻塞项）及 `E-P1-01`、`E-P2-01` 全部 3 项随行建议须在本轮一并清零，争取复验零遗留直接放行，不再留尾做 Zero-Drop 挂载。** |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：本次 B3-A 核心后端整体骨架非常扎实——云端实际存放路径与中文业务归档目录已经彻底解耦、电脑端拦截与数据库表结构对齐严密，也没有私自改公共数据契约或把“独立防删锁服务”假装成已完成。但我方逐行独立复核查出**两处技术两轮自审均漏检的硬伤**：第一，在“提交固化”接口里漏了“只能固化自己草稿”的校验，导致同项目其他专监或监理员只要传对照片编号，不仅能替别人把还没确认的草稿直接永久锁死，还能借“重复固化直接返回结果”把别人已提交的保密“00 非清单影像”全部套出来，直接穿透之前拍板的“专监仅看本人记录”隔离防线；第二，任务单第 13 条明确要求补齐的“大视频转存云端中断后不再回访的孤儿临时文件自动回收”漏做了，中断后的大文件会长期留在服务器磁盘上。此外还有 1 处中优状态边界（已闭环节点和别人的待整改节点仍可被挂新草稿）和 3 项体量很小的随行问题（重复的报错日志函数、数据库查询防非 JSON 报错、提交失败时顺手清临时文件）。按负责人 2026-12-25 拍板，以上问题均在本次改动面内，要求技术团队本轮一并清零、补齐回归测试并重跑门禁后送回快速复验，争取零遗留直接放行。
- **【精准口径与锚点（给 Agent / 开发看）】**：复核目标 `origin/feature/T-0032-b3a-evidence-core@26af94d`（相对 `origin/main@fec5f67`，44 文件，`+5852 / -251`）。六项重点核验中 **4 项 PASS**（`ADR-004` 物理/逻辑路径解耦、`EX-11` 渠道拦截、双库迁移/模型 AST 零漂移、`evidence_contract`/`RULE-03` 零改动且不冒充 `T-0028` 锁闭环），**2 项 FAIL**（`00_非清单` `E-03.3` 权限隔离被 `seal_media` 缺失创建人校验穿透 `T-0032-E-P0-01`；DoD #13 `remote_uploading` 孤儿临时文件回收漏实现 `T-0032-E-P0-02`），另检出 1 项 P1（`T-0032-E-P1-01`）与 1 组 3 项 P2（`T-0032-E-P2-01`）。裁定 **`Request Changes`**；按 2026-12-25 负责人裁定，**本轮必清零范围为 `E-P0-01` + `E-P0-02` + `E-P1-01` + `E-P2-01`（全部 3 子项）**，复验零遗留直放、不做 Zero-Drop 延期挂载。

---

## 二、DoD #1~#17 与六项重点独立核验表

| 核验专题 / 对应 DoD | 结论 | 独立核验代码锚点与实证 |
| :--- | :---: | :--- |
| **1. `ADR-004` 物理/逻辑路径解耦（DoD #8/#9/#14）** | **PASS** | • 云端物理键恒为 `evidence/{tenant_id}/{project_id}/{session_uuid}{ext}`（[`service.py:340`](../../src/backend/app/modules/mp/evidence/service.py)）；<br>• `B304` 逻辑路径由服务端调用 `evidence_contract` 命名 SSOT（`build_media_relpath`/`build_nonlist_relpath`/`build_paper_relpath`）生成，经 `MediaEvidenceMeta` 与文件名附加标识反向一致校验（[`media_service.py:336-426,534-569`](../../src/backend/app/modules/mp/evidence/media_service.py)）；<br>• 公开输出（`EvidenceMediaOutSchema`、`EvidenceUploadSessionOutSchema`、`EvidencePreviewOutSchema`）及同步清理的 6 个 `src/mp-app/` 文件均零暴露 `object_key`/`version_id`/`temp_path`；<br>• 预览与哈希核验响应统一 `Cache-Control: no-store`，`EX-15`（`409`）先持久化 `tampered` 状态与高危审计再抛错（[`media_service.py:873-1020`](../../src/backend/app/modules/mp/evidence/media_service.py)、[`error_codes.py:42`](../../src/backend/app/common/error_codes.py)）。 |
| **2. `EX-11` 渠道拦截与空白作废联动（DoD #10）** | **PASS** | • `Depends(require_mp_channel)` 全覆盖分片上传 5 路由（[`mp/evidence/controller.py`](../../src/backend/app/modules/mp/evidence/controller.py)）、媒体写 3 路由（[`mp/evidence/media_controller.py`](../../src/backend/app/modules/mp/evidence/media_controller.py)）及节点 `submit`/`rectify-close`（[`tenant/project_node/controller.py`](../../src/backend/app/modules/tenant/project_node/controller.py)）；<br>• `/tenant/evidence/media` 仅暴露 4 条只读路由（列表/详情/预览/哈希核验），无上传/草稿/`seal` 写入口；<br>• `_has_linked_evidence` 已补查 `biz_evidence_media`（`is_deleted=False` 且 `status in ("draft", "sealed")`），阻止含草稿/已固化媒体节点被空白作废（[`project_node/service.py:592-617`](../../src/backend/app/modules/tenant/project_node/service.py)）。 |
| **3. 双库迁移零漂移与 AST 模型一致性（DoD #8/#17 静态）** | **PASS** | • 独立 Python AST 解析 `26af94d` 全部 **19 份** Alembic 迁移：唯一单头 **`a9b0c1d2e3f4`**（`down_revision = "f8a9b0c1d2e3"`），`missing_parents=[]`，未改动旧迁移；<br>• `BizEvidenceMediaModel`（含 `ModelMixin`/`TenantModelMixin`/`UserMixin`）**48 列** ↔ 新迁移 **48 列**：`only_in_model=[]`、`only_in_mig=[]`、`col_diffs=[]`；<br>• 4 个外键全部 `ON DELETE RESTRICT`、3 个唯一约束（`upload_session_id`/`media_guid`/`object_key`）、12 个索引；全部 20 个标识符最长 **54 字符**（`fk_biz_evidence_media_project_node_id_biz_project_node`，≤64）；`upgrade` 建表与 `downgrade` 删表对称。 |
| **4. `evidence_contract` / `RULE-03` 零改动与不冒充 `T-0028`（DoD #16）** | **PASS** | • 差异路径扫描禁改区与 `.env*` 为 **`ZERO_FORBIDDEN_PATHS`**（`src/backend/evidence_contract/`、`docs/07-contracts/`、`vendor/`、冻结目录、`docs/01-review-reports/`、`docs/99-session-handoff/` 与 `.env*` 零触碰）；<br>• `26af94d:docs/07-contracts/prd-v3-ch6-evidence-contract.md` 与协同仓 `RULE-03` 正文逐字节 SHA256 完全一致（`03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`）；<br>• 后端 `app/` 全量检索 `put_object_legal_hold|put_object_retention|get_object_lock_configuration|BypassGovernanceRetention` 命中 **`NONE`**，`mp/evidence/` 与 `tenant/evidence/` 检索 `delete_object` 命中 **`NONE`**；`S3StorageAdapter.upload_evidence` 已移除 Legal Hold ON 调用，`lock_status` 保持 `pending`，未冒充 `T-0028` 生产锁闭环。 |
| **5. B2 遗留收口、并发与五表治理（DoD #1~#7/#12/#15）** | **PASS** | • `list_reviews` 对 `SP` 按 `node.category_code in actor_hazards` 只读放行，写 `_enforce_duty_gate` 不变（DoD #1）；<br>• `RoleService._ensure_no_active_tenant_holder` 置入 `with cleared_tenant_context():`，平台高权角色码比较两侧统一 `.strip().upper()`（DoD #2）；<br>• `GET /tenant/audit-logs` 补齐 `PageResultSchema` 分页与 `event_type`/`operator_user_id`/`project_id`/`start_time`/`end_time` 筛选并坚守 `source='tenant'`＋`tenant_id` 隔离（DoD #3，附 `E-P2-01.2` 防护加固）；<br>• `project/schema.py` `description` 补 `max_length=300`，`diff_target_version` 提示含 `未发布或已归档`（DoD #4）；<br>• `ProjectOutSchema`＋6 条输出路径 `director_mobile` 统一掩码脱敏（DoD #5）；<br>• `GET /projects/{project_id}/nodes/workbench` SQL 分组聚合严格复用 `_visible_project_nodes_stmt`（DoD #6）；<br>• `relock_project` 同版本幂等返回 `changed=False` 且零新增审计（DoD #7）；<br>• `add_review` 与 `void_project_node` 共享 `biz_project_node.lock_version` CAS 串行化（DoD #12）；<br>• `scripts/data_inventory.py` 与 `scripts/reset_test_data.py` 纳入五表、20 步 `RESTRICT` 安全删除顺序及 `baseline_version_id`/`standard_node_id` 冲突守卫完备（DoD #15）。 |
| **6. `00_非清单` `E-03.3` 权限隔离（DoD #11）** | **FAIL（P0）** | 读路径 `_scope_sql_condition`/`_media_visible`（[`media_service.py:210-245`](../../src/backend/app/modules/mp/evidence/media_service.py)）与 `00` 场景发起角色限制（`:312-319`）及超 5 分钟时钟漂移审计/跨日拦截（`:510-532,652-665`）均正确；但 **`seal_media` 漏校验 `media.created_id == user_id` 导致横向越权固化他人草稿及已固化元数据回显穿透 `E-03.3` 与 `SA` 隔离**（详见 `T-0032-E-P0-01`）。 |
| **7. 上传临时文件回收与多源护栏（DoD #13）** | **FAIL（P0）** | `create()` 预分配/`flush()` 异常 `_unlink`、租约过期重认领本地临时文件复核 SHA256/魔数/大小、`get_active_source_for_evidence()` 仅接受启用默认 S3 源（取消退化）及 `file_size` 引用 `settings.EVIDENCE_VIDEO_MAX_SIZE` 均已落实；但 **`remote_uploading` 不再回访会话的孤儿临时文件回收完全缺失**（详见 `T-0032-E-P0-02`；另 `commit()` 失败清理见 `T-0032-E-P2-01.3`）。 |

*备注：2 个新增前端关联修改范围说明——相对执行契约最初边界，本次额外同步了 6 个 `src/mp-app/` 文件以移除后端已下线的 `remote_key`/`remote_version_id` 消费，属必要契约对齐，未夹带原型回传或跨端组件库混用。另注：`src/backend/tests/test_t0032_evidence_media.py` 等 3 个新测试文件零 `skip`/`xfail`。*

---

## 三、分级问题清单与 2026-12-25 项目负责人拍板处置（本轮全清零）

### 1. `[T-0032-E-P0-01]`（Blocker / P0）`seal_media` 缺失创建人归属校验，横向越权固化并穿透 `E-03.3` / `SA` 隔离

- **【通俗说明（给人看）】**：在“把照片草稿提交固化”这个接口里，程序只检查了操作人是不是这个项目的监理，忘了检查这张草稿到底是不是本人拍的。结果同项目的另一名专监或监理员只要传入别人的照片编号，就能把别人还没确认的草稿直接永久锁死；更严重的是，对别人已经锁死的“00 非清单影像（综合督查、事故调查）”再调用一次固化，接口会按“重复固化直接成功”把整条记录的详细内容原样吐出来，彻底绕过了“专监和监理员只能看自己提交记录”的保密防线。
- **【精准锚点（给 Agent / 开发看）】**：
  - 位置：`26af94d:src/backend/app/modules/mp/evidence/media_service.py:690-726`（`EvidenceMediaService.seal_media`）。
  - 对照与触发路径：同文件 `delete_draft`（`:818`）已校验 `if media.created_id != user_id and appointment.role_code != "SZ"`；而 `seal_media` 仅调用 `_enforce_nonlist_role` / `_enforce_node_role`，既未校验 `media.created_id == user_id`，也未走 `_media_visible`：
    1. **穿透 `E-03.3`（越权读）**：同项目 `SP2` 持 `channel="mp"` 令牌对 `SP1` 已固化的 `00_非清单` 记录调用 `POST /api/v1/mp/evidence/media/{media_id}/seal` → 通过 `_enforce_nonlist_role("SP", scene)` → 命中 `:725` `if media.status == "sealed": return EvidenceMediaOutSchema.model_validate(media)`，直接 `200 OK` 返回全量元数据（`core_risk_brief`、`storage_path`、`gps`、`related_doc_nos`、`supervision_inspect_no`、`shooter_emp_no`、`sha256` 等）；
    2. **穿透 `SA` 隔离（越权读）**：同项目 `SA2` 对 `SA1` 的 `min_duty_role="SA"` 清单证据或 `00 跨类别应急演练` 已固化记录调用 `seal`，同样 `200 OK` 泄露全量元数据；
    3. **越权固化他人草稿（横向写）**：`SP2`/`SA2` 可在原拍摄人确认重拍前（`PRD [BR-36]`）将他人 `draft` 不可逆转为 `sealed`（而 `B008`/`B303` 仍锚定原拍摄人）。
  - 最小修复方案：在 `seal_media` 校验在任任命后、**进入 `if media.status == "sealed":` 之前**增加：
    ```python
    if media.created_id != user_id:
        raise self._error("仅媒体草稿创建人可执行提交固化", RET.FORBIDDEN)
    ```
    并顺手补充 `tampered` 草稿拦截（`if media.integrity_status == "tampered":` → `409 error_codes.EVIDENCE_INTEGRITY_MISMATCH`）。
  - 复验标准：新增回归覆盖 `SP2` 调 `SP1` 的 `00_非清单`（`draft` 与 `sealed`）、`SA2` 调 `SA1` 的清单/`00 跨类别应急演练`（`draft` 与 `sealed`）均返 `403` 且不改状态、不回显元数据；原创建人幂等 `seal` 保持 `200` 且 `attested_at` 不变；`tampered` 草稿 `seal` 返 `409 EX-15`。
- **【已确认处置（2026-12-25 负责人拍板）】**：**本轮必清零阻塞项。**

### 2. `[T-0032-E-P0-02]`（Blocker / P0）DoD #13 显式要求的“`remote_uploading` 不再回访会话临时文件受控回收”漏实现

- **【通俗说明（给人看）】**：任务单第 13 条明确要求，当大视频传到一半卡在“正在转存云端”状态、用户再也没重新打开这个上传任务时，系统要有机制把留在服务器磁盘上的临时文件安全清理掉，防止磁盘被撑满。核查代码发现，清理函数只扫了“上传中”和“已失败”两种状态，把“转存云端中”完全排除在外，也没有对应的清理任务或测试，属于遗漏的必做项。
- **【精准锚点（给 Agent / 开发看）】**：
  - 位置：`26af94d:src/backend/app/modules/mp/evidence/service.py:296-322`（`_cleanup_expired`）、`:375-387`（`get`）；对照 `T-0032` DoD #13（承接 `T-0015 #30` / `T-0024-P2-01`）。
  - 实证：`_cleanup_expired` 仅过滤 `BizEvidenceUploadSessionModel.status.in_(["uploading", "failed"])`（`:303`、`:315`）；全仓检索 `remote_uploading` / `cleanup_expired` 无任何针对不再回访 `remote_uploading` 会话的回收逻辑；`test_t0032_evidence_media.py` 仅验证了客户端再次主动调用 `complete()` 时的过期租约重认领。
  - 最小修复方案：在 `_cleanup_expired` 增加对 `status == "remote_uploading"` 且同时满足 **`expires_at <= now` AND `(remote_started_at IS NULL OR remote_started_at <= now - REMOTE_UPLOAD_LEASE)`** 的候选会话回收；更新时必须带 `id + lock_version + status == "remote_uploading" + finalization_token` 条件 CAS 置 `status="expired"`（防止与活跃 `complete()` 并发冲突），仅在 `rowcount == 1` 时 `_unlink(temp_path)`。
  - 复验标准：新增 2 条回归——① 不再回访的已过期且租约已超时 `remote_uploading` 会话在触发 `_cleanup_expired` 后置为 `expired` 且临时文件被删除；② 租约未超时（或尚未过 `expires_at`）的活跃 `remote_uploading` 会话不被误清理、临时文件保留。
- **【已确认处置（2026-12-25 负责人拍板）】**：**本轮必清零阻塞项。**

### 3. `[T-0032-E-P1-01]`（Minor / P1）`create_draft` / `seal_media` 未校验关联项目节点终态与 `pending_rectify` 下 `E-01` 跨 `SA` 限制

- **【通俗说明（给人看）】**：按业务规则，已经闭环完成的节点不能再往里追加新照片（补录应新选加节点）；处于“待整改复查”的节点，除了原本拍隐患的那位监理员、对应类别专监或总监外，其他监理员不能插手补拍。但现在新建草稿和固化接口只检查了节点存不存在、角色够不够，没检查节点是不是已经闭环、也没拦住其他监理员往别人的待整改节点里挂新照片。
- **【精准锚点（给 Agent / 开发看）】**：
  - 位置：`26af94d:src/backend/app/modules/mp/evidence/media_service.py:453-470`（`create_draft`）、`:712-722`（`seal_media`）；对照 `DEC-005 §2.4`、`PRD §5.6.1 [BR-39]` 与既有 [`project_node/service.py:373,457,468`](../../src/backend/app/modules/tenant/project_node/service.py)。
  - 最小修复方案：① 清单媒体在 `create_draft` 与 `seal_media` 校验 `node.node_status in ("pending", "pending_rectify")`，`closed_normal`/`closed_rectified` 返 `409`；② 当 `node.node_status == "pending_rectify"` 且 `appointment.role_code == "SA"` 时校验 `node.submitted_by_user_id == user_id`，否则返 `403`（`error_code=error_codes.NODE_DUTY_ROLE_FORBIDDEN`）。
  - 复验标准：新增回归覆盖已闭环节点（`closed_normal`/`closed_rectified`）挂草稿/固化返 `409`，以及 `SA2` 对 `SA1` 的 `pending_rectify` 节点挂草稿/固化返 `403 NODE_DUTY_ROLE_FORBIDDEN`，同时 `SA1`、对应类别 `SP` 与 `SZ` 仍正常放行。
- **【已确认处置（2026-12-25 负责人拍板）】**：**要求本轮一并清零，不再留尾做 Zero-Drop 挂载。**

### 4. `[T-0032-E-P2-01]`（Low / P2）三项改动面内轻量随行问题

- **【通俗说明（给人看）】**：有 3 处体量很小、就在本次修改文件里的收口细节：① 手机端和电脑端两个文件抄了两份一模一样的“禁缓存报错返回”小函数，而且服务端 500 级错误只记成普通警告，建议合成一份并按错误级别记录日志；② 企业审计日志按项目筛选时，兼容 MySQL 的写法遇到历史异常非 JSON 文本可能直接报错，建议加一层格式合法判断；③ 创建上传会话时，如果最后一步“正式提交数据库”失败，此前预建的临时文件可能漏删，建议一并兜底清掉。
- **【精准锚点（给 Agent / 开发看）】**：
  1. **`_no_store_error` 去重与日志分级**：`mp/evidence/media_controller.py:41-56` 与 `tenant/evidence/controller.py:35-50` 抽取单一公共辅助函数，按 `exc.status_code >= 500` 记 `logger.error`，其余记 `logger.warning`（维持 `Cache-Control: no-store` 且不泄露物理键/`VersionId`/预签名 URL）；
  2. **MySQL 审计 JSON 提取防 Error 3141**：`tenant/member/service.py:466` 在 MySQL 分支对 `TEXT` 列 `plat_identity_audit.detail` 调用 `json_extract` 前增加 `func.json_valid(detail) == 1` 守卫（与现有条件 `AND` 组合）；
  3. **上传会话 `commit()` 失败临时文件清理**：`mp/evidence/controller.py:31-34`（及 `service.py` `create()` `:364-373`），当前 `try/except: _unlink` 仅覆盖 `db.flush()`，未覆盖控制器 `await db.commit()` 失败路径；需确保 `commit()` 异常时同样 `_unlink(temp_path)`（可下沉 `commit` 至服务层或暴露清理兜底），完整闭合 `T-0015 #30` 原文 `flush()/commit()` 要求。
- **【已确认处置（2026-12-25 负责人拍板）】**：**全部 3 项要求本轮一并清零，争取复验零遗留直接放行，不再留尾做 Zero-Drop 挂载。**

---

## 四、专家亲自实证项 vs 受环境限制未覆盖边界

| 验证项 | 验证主体与方式 | 结果与客观边界 |
| :--- | :--- | :--- |
| **`fec5f67..26af94d` 全量静态代码与测试审阅** | **专家亲自执行** | 全部 44 个变更文件逐文件核验；检出 2 P0（`E-P0-01`、`E-P0-02`）、1 P1（`E-P1-01`）、1 组 3 项 P2（`E-P2-01`）。 |
| **Alembic 19 份迁移 DAG 与 48 列模型/迁移比对** | **专家亲自实跑（Python AST）** | 19 份迁移唯一单头 `a9b0c1d2e3f4`（`down_revision = f8a9b0c1d2e3`）、`missing_parents=[]`；48/48 列零差异、20 个标识符最长 54 字符（≤64）、4 FK 全 `RESTRICT`、3 UQ、12 索引。 |
| **B6 契约与协同仓 `RULE-03` 逐字节校验** | **专家亲自实跑（SHA256）** | 双方正文 SHA256 均为 `03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`（`B6 == R3: True`）。 |
| **禁改区、敏感文件与对象锁/删除扫描** | **专家亲自实跑（`git diff` / `git grep`）** | `ZERO_FORBIDDEN_PATHS`；后端 `app/` 零对象锁调用；媒体模块零 `delete_object`；3 个新增测试文件零 `skip`/`xfail`。 |
| **`tech_self_check.py` / `pytest` / 双库迁移往返 / 前端检查** | **受本机环境限制未复跑** | 本机无 `src/backend/.venv`（缺 `sqlalchemy`/`alembic`/`pydantic`/`pytest`/`fastapi`/`boto3`/`pymysql`/`ruff`）、无本地 MySQL/Redis/ROS 凭据与微信开发者工具；未本地复跑门禁、测试套件、SQLite/MySQL 8.0.46 `compare_metadata=0` 及前端 `vitest`/`vue-tsc`/`eslint`（留待技术返修后随新增回归一并重跑附实证）。 |
| **未覆盖外部边界（双方均未实跑）** | **诚实边界声明** | 真实雨云 ROS 端到端链路、生产凭证隔离与独立锁服务（由 `T-0028` 承接）、微信小程序真机视觉与 B3-B 法定台账/归档 ZIP 导出均不在本卡实测范围。 |

---

## 五、返修与二次复验要求

1. **原分支增量返修**：请技术团队基于既有分支 **`feature/T-0032-b3a-evidence-core`**（`@ 26af94d`）做**增量提交**（不要重写历史，不要另开新卡），一次性清零 **`E-P0-01`、`E-P0-02`、`E-P1-01` 与 `E-P2-01` 全部 3 项**；严禁触碰 `src/backend/evidence_contract/`、`docs/07-contracts/`、`RULE-03`、`vendor/` 及未跟踪 `.env*` 文件（注意 `TR-2` 提示工作区存在 4 个未跟踪 `.env` 文件，提交须显式路径暂存）。
2. **必附实跑证据**：返修提交后请补跑：
   - 本次新增全部回归测试（`E-P0-01` 横向固化/E-03.3/SA/tampered、`E-P0-02` 孤儿 `remote_uploading` 回收与活跃租约保护、`E-P1-01` 终态节点与 `pending_rectify` 跨 `SA`、`E-P2-01` 3 项单测/日志与 `commit()` 异常清理）及受影响既有回归套件（`test_t0032_*`、`test_evidence_upload.py`、`test_s3_evidence_upload.py`、`test_error_code_single_source.py`）；
   - `python3 scripts/tech_self_check.py --base origin/main`（确保 exit `0`）；
   - 如涉及改动 `tenant/member/service.py` MySQL 分支，确认在真实 MySQL 8.0 回归中 `json_valid` 语法与结果通过。
3. **转球回执**：完成后将新提交 Commit Hash 与实跑结果摘要追加至飞书看板 **`T-0032`**，将 `当前接球角色` 转回 **`评审专家`**、`状态` 改为 `待接手` 触发快速复验；若复验全部通过将零遗留直接 **`Approve`** 放行合入 `main`。
4. **红线声明**：本报告仅写入工程仓专家白名单路径（`docs/01-review-reports/`），未修改任何业务/迁移/测试/前端代码，未触碰 `vendor/`、历史冻结目录、`docs/99-session-handoff/tech/` 或协同仓文件。
