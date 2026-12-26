# `T-0036` B3-B 合规出证、法定台账导出、归档销毁与双端前置 3 接口独立复核报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0036`**（`P0-阻塞主线`，`record_id: reczz28qBR6ocZAW`，拆自未关闭预备卡 `T-0015`） |
| 复核对象 | 工程仓分支 **`origin/feat/t0036-b3b-compliance-and-pre-fe-apis`**（送审 HEAD **`fbb034fee11bb908ae5ca4f691317aeeb67b48fb`** / `fbb034f`，开发提交 `d7d3f94` → 自审返修 `baf5ea6` → 二审落盘 `fbb034f`，对比基线 **`origin/main@d677c2198d0e54c4a041f3e45442a0bfdb3555f5`** / `d677c21`，`33` 个文件、`+5351 / -61` 行，`git merge-tree` 零冲突） |
| 复核依据 | ① 飞书看板 `T-0036` DoD #1~#10（承接 `T-0015` `#21`后端/`#23.②`/`#29`导出侧/`#40`/`#41`后端/`#44.③`）；<br>② 技术团队内部两轮自审 `docs/05-verification/internal-reviews/TR-20261226-t0036-b3b-compliance-and-pre-fe-apis.md` 与 `TR-20261226-t0036-b3b-compliance-and-pre-fe-apis-2.md`（`Ready for Expert Review`）；<br>③ 协同仓权威基线（`origin/main@f9c6691`）：`DEC-003`、`DEC-004`、`DEC-005`（含 §六 `@ c909fe3`）、`RULE-01 v1.2`、`RULE-03`（`2026-12-18-adr004-v1`）、`RULE-04`、PRD 冻结基线 `handoff/00-prd-v3.0-master-text-v1.1 @ 3ce2779`；<br>④ 工程仓 `docs/03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md` 与飞书看板 `T-0028` DoD #7（2026-12-23 项目负责人拍板防倒填取较晚值兜底公式）；<br>⑤ **2026-12-26 项目负责人确认拍板口径（方案 A：`Request Changes`）**。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、迁移脚本、测试代码、前端代码或协同仓文件：<br>1. 逐文件审阅 `d677c21..fbb034f` 全部 33 个变更文件及相关既有契约（`evidence_contract/{dictionaries,naming,retention,schemas}.py`、`router_class.py`、`tenant_permission.py`、`auth/service.py`、`project/service.py`、`mp/evidence/{model,schema,media_service,response}.py`、`node_ext/service.py`、`task/storage/node/service.py`）；<br>2. 在本机执行独立 Python AST 语法校验、20 份 Alembic 迁移 DAG 与 27 个新标识符 ≤64 字符解析、B6 契约生成物与协同仓 `RULE-03` 逐字节 SHA256 比对、禁改区/敏感路径/高权对象锁与删除 API 扫描，以及 ORM 模型 ↔ `scripts/data_inventory.py` 表覆核；<br>3. 如实标注环境边界：本机无 `src/backend/.venv`（缺 `fastapi`/`sqlalchemy`/`pydantic`/`alembic`/`pytest`/`ruff`/`openpyxl`），无运行中 MySQL 8.0 / Redis / 雨云 ROS 凭据，未在本地复跑 `tech_self_check.py`、`ruff check --no-fix`、9 组 SQLite `pytest`、MySQL 8.0 迁移往返与 `compare_metadata` 及真实 ROS S3 联调（详见第四节）。 |
| **最终裁定** | **`Request Changes` —— 1 Blocker（P0） / 0 Minor（P1） / 2 Low（P2）**<br>退回 `技术团队` 基于原分支 `feat/t0036-b3b-compliance-and-pre-fe-apis`（`@ fbb034f`）增量返修。**按 2026-12-26 项目负责人拍板：`T-0036-E-P0-01` 为阻塞项，必须补齐代码与对抗单测后再合入 `main`；建议返修时顺手收口 `T-0036-E-P2-01`；`T-0036-E-P2-02` 不强求本次改动。** |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：这次技术团队把一期业务后端最后一块拼图（四维检索与单据互查、5 张法定台账导出、按六段目录打证据包并逐件重算防篡改哈希、期满凭线下签字审批单受控销毁，以及双端联调前最后 3 个刚需接口）整体做得很扎实：角色权限把得严、Excel 防公式注入和审批单附件防伪造都到位，也没有碰任何云盘删文件或解锁的禁区。但在核对“到期销毁”规则时，发现 **1 个实打实的合规防线缺口**：系统目前只按「项目实际竣工日期」往后推 3 年或 5 年算到期，没有按您 12-23 拍板的防倒填兜底规则把「项目最后一条已存证照片的时间」一起取较晚值。由于点竣工时并不拦截倒填历史竣工日期，管理员今天刚存证的新照片，只要点竣工时把竣工日期填成 4~6 年前（例如 `2020-01-01`），系统就会立刻放行在业务层把它“销毁脱敏”（清空部位/备注/GPS、拦住预览下载并踢出后续归档包），既绕过法定 3 年/5 年保护期，也与后续云端防删锁到期时间打架。按项目负责人 2026-12-26 确认的方案 A，退回技术团队在原分支补齐防倒填兜底代码与对抗测试，建议顺手收口 `E-P2-01` 的 3 处轻量防护（`E-P2-02` 分页优化不强求本次改动），完成二轮独立技术自审后再快速复验放行。
- **【精准口径与锚点（给 Agent / 开发看）】**：复核目标 `origin/feat/t0036-b3b-compliance-and-pre-fe-apis@fbb034f`（对比基线 `origin/main@d677c21`，33 文件 `+5351 / -61`）。DoD #1~#10 中 **9 项 PASS**（#1/#2/#3/#5/#6/#7/#8/#9/#10）、**1 项 FAIL**（#4，检出 **`T-0036-E-P0-01`**：`compliance/helpers.py:255-256` `evaluate_media_retention` 未纳入 `T-0028` DoD #7 拍板的 `max(actual_completion_date, 项目最后一条已固化证据 B302 日期) + 3/5年` 防倒填兜底公式）；另记 2 项 Low（`T-0036-E-P2-01` 建议返修顺手收口，`T-0036-E-P2-02` 不强求本次改动）。正式裁定 **`Request Changes`**。

---

## 二、DoD #1~#10 逐项三层交叉核验总表

| DoD 项 | 结论 | 独立核验代码锚点与实证 |
| :---: | :---: | :--- |
| **#1 四维检索与双向追溯** | **PASS** | `compliance/controller.py` + `compliance/service.py:291-435` + `compliance/helpers.py:60-109`：覆盖 `B002(01~11+00)`/`B003`/`B005`/8 类确定性 `duty_tag` 及 `B001/B004/B008/B009/B011/B103/B105/B106`；`trace(mode="doc")` 精确分段匹配杜绝 `A.0.3` 误中 `A.0.30`；角色裁剪严格对齐 `表 3-6B` 与 `E-03.3`（`SZ`/`Owner`/`tenant_evidence_export` 全量，`SP` 所绑类＋本人 `00`，`SA` 仅本人且 `00` 限应急演练，仅持 `project_member_assign` 管理员返 `403`）。 |
| **#2 5-Sheet 法定台账 `.xlsx`（含 `T-0015 #21`）** | **PASS** | `compliance/excel_builder.py:31-425` + `compliance/service.py:191-197,439-526`：10 项通用表头自动预填，仅允许补填 4 项缺省字段（`extra="forbid"`）且不回写 `biz_project`；5 张表精确 **18 / 9 / 9 / 12 / 11 列**、类别严守 `01~11`、表 4 明示暂停令须 `SZ` 签发、线下签字/专家人数列标准留白；全量单元格经 `sanitize_excel_cell`（`helpers.py:112`，覆盖 `=,+,-,@,\t,\r` 及前导空白绕过）；`Cache-Control: no-store`＋审计落库；`SA` 与无 `tenant_evidence_export` 管理员均返 `403`。 |
| **#3 异步归档 ZIP、99 总索引与 SHA256 阻断（含 `#23.②`/`#29 导出侧`）** | **PASS** | `compliance/archive_worker.py` + `compliance/service.py:530-864` + `tenant/evidence/controller.py:107-126`：单头持久化表 `biz_evidence_archive_job`＋异步任务；只读拉流 ADR-004 物理键并逐件重算 `SHA256` 比对 `B301`，对已标 `tampered` 及实时校验不一致均前置/实时阻断并记 `severity: "critical"` `evidence_tamper_alert` 审计；ZIP 严按 `B304` 6 段路径（`safe_b304_zip_arcname`，`helpers.py:175`）与顶层 `{project_code}/99_竣工归档总索引/` 双总表组织；`hazardClosedCount` 按 `project_node_id` 集合去重（`excel_builder.py:475-491`）；单件下载 `SA` 返 `403`、篡改返 `409 EX-15`＋`no-store`。 |
| **#4 四档留存、`has_defect` 保底与受控销毁** | **FAIL（见 `E-P0-01`）** | 四档分类、`has_defect=true` 风险节点全量永久保底（`helpers.py:238-287`，返 `403 EX-16`）、仅限 `TENANT_OWNER`/获 `tenant_evidence_export` 管理员（`service.py:937`）、审批单 `APPROVAL_MAX_BYTES + 1` 有界读取（`controller.py:230`）＋扩展/MIME/魔数校验（`helpers.py:337`）、`verify_operator_password` 账号级 5 错锁 15 分钟＋`OperationLogRoute` 零明文泄漏、逻辑脱敏留痕与零云端删除/解锁（`cloud_lock_handoff_status="pending_t0028"`）均达标；**唯一阻塞缺口为 `evaluate_media_retention` 未纳入防倒填取较晚值兜底公式（`T-0036-E-P0-01`）**。 |
| **#5 隐患销项 4 项齐件校验（`T-0015 #40` / `DEC-005 §六`）** | **PASS** | `project_node/service.py:440-471,595`：校验同 `project_node_id` 下 `status="sealed"`、`is_deleted=False` 且 `integrity_status != "tampered"` 的 4 项必齐组合（`photo/video+QZ`、`paper+QZ`、`photo/video+HW`、`paper+HW`），缺项返 `409 RECTIFY_EVIDENCE_INCOMPLETE` 并明示缺项；且核验 `mp/evidence/media_service.py` 与 `evidence_contract/schemas.py` 确认 `paper+QZ`/`paper+HW` 可正常创建与固化、无死锁。 |
| **#6 `pending_rectify` 受控更新（`T-0015 #41`）** | **PASS** | `project_node/controller.py:106-119` + `schema.py:51-112` + `service.py:473-556`：仅在监项目＋`pending_rectify` 态放行，校原留证人/绑类 `SP`/`SZ`；`extra="forbid"` 禁传 `rectify_note`，`submit_note ≤ 500`，`rectify_deadline` 东八区 `23:59:59+08:00` 归一；按 `model_fields_set` 局部更新、强制 `expected_lock_version` 乐观锁并写企业审计。 |
| **#7 项目级节点选加目录（`T-0015 #44.③`）** | **PASS** | `node_ext/controller.py:89-114` + `schema.py:174-198` + `service.py:588-731`：复用 `assemble_project_nodes()`（仅启用未删标准与扩展节点）；强制 `require_project_role`（未任命企业管理员/拥有者返 `403`）；按 `SZ`/`SP`/`SA` 精准裁剪（未标 `min_duty_role` 绝不兜底为 `SA`），`standard_node_id` 与 `tenant_node_ext_id` 严格互斥。 |
| **#8 测试治理同步** | **PASS** | `scripts/data_inventory.py` 与 `scripts/reset_test_data.py` 已完整纳入 `biz_evidence_archive_job` / `biz_evidence_disposal_record`（22 步子→父删序排在 `biz_evidence_media`/`biz_project` 之前），不拉取 `package_path`/`attachment_storage_path`/`approver_name`。 |
| **#9 非目标护栏** | **PASS** | 全分支零触碰 `vendor/`、`evidence_contract/`、`docs/07-contracts/`、`src/platform-web/`、`src/mp-app/`、`src/tenant-web/` 及 `.env*`；`docs/07-contracts/prd-v3-ch6-evidence-contract.md` 与协同仓 `RULE-03` 逐字节 `SHA256` 一致（`03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`）；`compliance/` 全目录零云端删除/解锁/Retention/Bypass 调用。 |
| **#10 迁移单头与结构规范** | **PASS** | Alembic 全仓 20 个迁移保持唯一单头 `b0c1d2e3f4a5`（父 `a9b0c1d2e3f4`），27 个新标识符全部 `≤ 64` 字符，全部外键显式 `ondelete="RESTRICT"`，`downgrade()` 逆序对称清表；31 个变更 Python 文件全部通过独立 AST 语法校验。 |

---

## 三、分级问题清单与 2026-12-26 项目负责人拍板处置

### 1. `[T-0036-E-P0-01]`（Blocker / P0）到期留存判定未落实「实际竣工日期 vs 项目最后一条已固化证据 B302 日期取较晚值」防倒填兜底，存在提前逻辑销毁新证据的合规旁路

- **【通俗说明（给人看）】**：现在企业管理员在项目点“已竣工”时，系统只检查竣工日期不能早于开工日期（开工日期还是选填的），并不拦住把竣工日期填成 4~6 年前。由于本次销毁接口只拿这个手填的「实际竣工日期」往后推 3 年或 5 年算到期，只要今天刚拍完存证的照片把项目竣工日期倒填成 `2020-01-01`，系统立刻就会判定“已满 6 年可销毁”，允许马上把今天刚存的证据做逻辑销毁（抹掉部位/备注/GPS、不让预览下载，并从之后的证据包里剔除）。这不仅绕过了法定 3 年/5 年留存底线，也和项目负责人 12-23 在 `T-0028` 拍板的防倒填兜底规则冲突。须在算到期日时自动拿「实际竣工日期」和「项目最后一条已固化证据的平台存证日期」两者取较晚的那个再加 3 年/5 年，彻底堵死倒填漏洞，同时不影响正常项目晚几天补录单据。
- **【精准锚点（给 Agent / 开发看）】**：
  - 位置与实证：
    - `fbb034f:src/backend/app/modules/tenant/compliance/helpers.py:204,255-256`（`evaluate_media_retention`）：直接以 `retain_until = add_years_safe(completion_date, retention_years)` 计算留存期满日；
    - `fbb034f:src/backend/app/modules/tenant/compliance/service.py:868-918,920-984`（`list_retention_status` / `execute_controlled_disposal`）：调用 `evaluate_media_retention` 时未传入项目级 `MAX(attested_at)`；
    - `src/backend/app/modules/tenant/project/service.py:250-256`（`change_project_status`）：允许 `actual_start_date` 为空且不校验 `actual_completion_date` 不早于证据 `attested_at`；
    - 本分支自身测试 `fbb034f:src/backend/tests/test_t0036_b3b_compliance_and_pre_fe.py:893-928,1072-1080` 已直接复现该路径：当日（`2026-12-26`）固化的 `m_routine` / `m_old` 仅通过 `POST /tenant/projects/{pid}/status` 传入历史 `actual_completion_date`（如 `2020-01-01`），即在 `POST /compliance/disposals` 返回 `201` 并置 `status="disposed"`、清空 `site_location_desc`/`supplement_note`/`gps`、退出后续归档 ZIP（`archive_worker.py:122` 仅打包 `status="sealed"`）。
  - 依据冲突：违背 `PRD §5.7.4 [BR-44]` / `EX-16` 未满法定 3/5 年禁毁红线，并与项目负责人 **2026-12-23 在 `T-0028` DoD #7 拍板的防倒填取较晚值兜底公式**（`RetainUntilDate = max(actual_completion_date, 项目最后一条已固化证据 B302 日期) + 3 年 / 5 年`）发生业务层与未来云端锁层分裂。
  - 最小可行修复方案（零迁移、零表结构变更）：
    1. 在 `compliance/helpers.py:evaluate_media_retention(...)` 增加可选参数 `project_last_attested_date: date | None = None`，计算东八区起算基线 `base_date = max([d for d in (completion_date, project_last_attested_date, media_attested_cn_date) if d is not None])`，据此计算 `retain_until = add_years_safe(base_date, retention_years)`；
    2. 在 `compliance/service.py` 的 `list_retention_status`、`execute_controlled_disposal`（及需要展示 `disposal_state` 的 `search_evidence` / `trace_evidence`）聚合查询同项目已固化/已处置媒体的 `MAX(BizEvidenceMediaModel.attested_at)` 转为东八区日期传入；
    3. 保持数据库迁移与 API 响应字段结构不变（`actual_completion_date` 保持原值，`retain_until_date` / `retention_expires_at` 体现防倒填兜底后的真实到期日）；
    4. 同步更新 `test_t0036_b3b_compliance_and_pre_fe.py`：到期销毁正例同步回拨样本 `attested_at`，并新增对抗用例验证“今日固化证据＋倒填历史 `actual_completion_date = 2020-01-01`”时 `list_retention_status` 显示 `retained_locked` 且 `POST /compliance/disposals` 强拦 **`409 EX-16`**。
  - 复验标准：倒填历史竣工日期无法绕过 3/5 年到期校验；真实回拨竣工日与 `attested_at` 满 3/5 年后仍可正常凭审批单与密码受控销毁。
- **【已确认处置（2026-12-26 负责人拍板）】**：**阻塞项，必须补齐代码与对抗单测后再合入 `main`。**

### 2. `[T-0036-E-P2-01]`（Low / P2）归档 ZIP 下载异常禁缓存、包哈希空值 fail-closed 及单件下载提交异常临时文件兜底

- **【通俗说明（给人看）】**：归档包在下载前如果已被篡改阻断或报错，响应头没有顺手加上“禁止浏览器缓存”标记；同时建议将包哈希缺失改为默认拒绝下载，并防止单件下载在极罕见的数据库提交失败时残留临时文件。
- **【精准锚点（给 Agent / 开发看）】**：
  1. `fbb034f:src/backend/app/modules/tenant/compliance/controller.py:179-191`（`download_archive_job_controller`）：捕获 `CustomException` 时返回 `Cache-Control: no-store`（对齐 `tenant/evidence/controller.py:114-116` 的 `no_store_error`）；
  2. `fbb034f:src/backend/app/modules/tenant/compliance/service.py:690`：建议改为 fail-closed：`if not job.package_sha256 or digest.hexdigest().lower() != job.package_sha256.lower():`（大文件哈希计算可酌情移至 `asyncio.to_thread`）；
  3. `fbb034f:src/backend/app/modules/tenant/compliance/service.py:863`：若 `await self.db.commit()` 抛异常，在 `except Exception:` 中 `tmp_path.unlink(missing_ok=True)` 后再 `raise`。
- **【已确认处置（2026-12-26 负责人拍板）】**：**建议技术团队返修时顺手收口。**

### 3. `[T-0036-E-P2-02]`（Low / P2）四维检索未传 `duty_tag` 时的全量内存分页扩展性备注

- **【通俗说明（给人看）】**：四维检索页面目前每次翻页都会把整个项目的所有照片先查进后端内存算完标签再切片返回；项目早期照片少时完全够用，后续大型项目积累到上万张照片时，没按“8 类履职标签”筛选的常规翻页可以改为数据库直接分页，节省内存和响应时间。
- **【精准锚点（给 Agent / 开发看）】**：`fbb034f:src/backend/app/modules/tenant/compliance/service.py:349-367`（`search_evidence`）：当 `duty_tag is None` 时可直接由 SQL `COUNT(*)` + `OFFSET/LIMIT` 分页后再构造 `ComplianceEvidenceItemOutSchema`，仅在传入 `duty_tag` 时走全量确定性映射过滤。
- **【已确认处置（2026-12-26 负责人拍板）】**：**不强求本次改动，留待后续大数据量阶段按需优化。**

---

## 四、专家亲自实证项 vs 受环境限制未覆盖边界

| 验证项 | 验证主体与方式 | 结果与客观边界 |
| :--- | :--- | :--- |
| **Git 拓扑、禁改区与 33 文件逐行审查** | **专家亲自执行** | `origin/main@d677c21` ↔ `fbb034f` 全部 33 个变更文件逐行审阅；`FORBIDDEN_PATHS = []`、`git merge-tree --write-tree` 零冲突。 |
| **Alembic 20 份迁移 DAG 与标识符校验** | **专家亲自实跑（Python AST）** | 全仓 20 个迁移唯一单头 **`b0c1d2e3f4a5`**（父 `a9b0c1d2e3f4`），27 个新标识符全部 `≤ 64` 字符，全部 FK 显式 `ondelete="RESTRICT"`，`downgrade()` 逆序对称清表。 |
| **B6 契约与协同仓 `RULE-03` 逐字节校验** | **专家亲自实跑（SHA256）** | 双方正文 SHA256 均为 `03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`（`match=True`）。 |
| **AST 语法、敏感/禁调扫描与 ORM 表覆核** | **专家亲自实跑** | 31 个变更 Python 文件 `AST_ERRORS=[]`；`compliance/` 全目录零 `delete_object`/`delete_objects`/`put_object_legal_hold`/`put_object_retention`/`BypassGovernanceRetention`/`print`/`breakpoint`/`TODO`/`FIXME`；`src/backend/app/modules/` 新增表在 `scripts/data_inventory.py` 零遗漏（`reset_test_data.py` 22 步 `RESTRICT` 删序）。 |
| **`tech_self_check.py` / `ruff` / `pytest` / MySQL 8.0 迁移往返** | **受本机环境限制未复跑（技术侧自报）** | 本机无 `src/backend/.venv`（缺 `fastapi`/`sqlalchemy`/`pydantic`/`alembic`/`pytest`/`ruff`/`openpyxl`），无运行中 MySQL 8.0 / Redis / 雨云 ROS 凭据；未本地独立复跑 `tech_self_check.py`、`ruff check --no-fix`、9 组 SQLite `pytest`（技术侧自报 `152 passed / 0 failed`）、真实 MySQL 8.0 `alembic` 升降级往返与 `compare_metadata=0` 及 `data_inventory.py` 31 表盘点。 |
| **未覆盖外部边界（双方均未实跑）** | **诚实边界声明** | 不含前端页面开发；未做真实雨云 ROS S3 流式下载/归档端到端联调；生产对象锁独立服务与上传凭证权限隔离仍由 **`T-0028`**（上线前强制门禁）承接，本卡不构成生产防删权限闭环。 |

---

## 五、返修与二次复验要求

1. **原分支增量返修**：请技术团队基于既有分支 **`feat/t0036-b3b-compliance-and-pre-fe-apis`**（`@ fbb034f`）做**增量提交**（不要重写历史，不要提前合入 `main`），必清零 **`T-0036-E-P0-01`**（建议顺手收口 **`T-0036-E-P2-01`**；**`T-0036-E-P2-02`** 不强求本次改动）；严禁触碰 `src/backend/evidence_contract/`、`docs/07-contracts/`、`RULE-03`、`vendor/` 及未跟踪 `.env*` 文件。
2. **必附实跑证据**：返修提交后请补跑：
   - 新增的 `T-0036-E-P0-01` 防倒填对抗回归（当日固化证据＋倒填 `actual_completion_date = 2020-01-01` 时 `retained_locked` 且 `POST /compliance/disposals` 返 `409 EX-16`）及调整后的到期销毁正例与关联套件（`test_t0036_b3b_compliance_and_pre_fe.py` 等）；
   - `python3 scripts/tech_self_check.py --base origin/main`（确保 exit `0`）；
   - 完成二轮独立技术自审报告（确认无新增 P0/P1）。
3. **转球回执**：完成后将新提交 Commit Hash 与实跑结果摘要追加至飞书看板 **`T-0036`**，将 `当前接球角色` 转回 **`评审专家`**、`状态` 改为 `待接手` 触发快速复验放行。
4. **红线声明**：本报告仅写入工程仓专家白名单路径（`docs/01-review-reports/`），未修改任何业务/迁移/测试/脚本/前端代码，未触碰 `vendor/`、历史冻结目录、`docs/99-session-handoff/tech/` 或协同仓文件。
