# `T-0009` 前置技术债清零、上传配置解锁与项目基线 `relock` 分支（`2f2f0e3`）独立复核放行报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0009`**（`P1-本周必做`） |
| 复核对象 | 工程仓分支 **`origin/feat/t0009-tech-debt-and-relock`**（Commit **`2f2f0e3`**，基于 `main` 基线 **`1fa95a9`**；合计变更 **`31` 个文件、`+1583 / -98` 行**；按双角色视角隔离红线跳过读取 `docs/99-session-handoff/tech/CURRENT.md`，对其余 **`30` 个变更文件**逐行审查） |
| 复核依据 | ① [`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](./E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)（`4ef4d93` §5 遗留 7 项非阻塞随行建议）；<br>② [`E-review-g01-node-library-and-migrations-2026-12-07.md`](./E-review-g01-node-library-and-migrations-2026-12-07.md)（`7d1261e` 登记之 `M-01`~`M-03` 3 项 P1 与 `L-01`~`L-02` 2 组 P2）；<br>③ [`hardening-and-dec005-prep-verification-2026-12-03.md`](../05-verification/hardening-and-dec005-prep-verification-2026-12-03.md) §3（`MAX_FILE_SIZE=10MB` 与未放行 `.mp4` 配置阻塞点）；<br>④ 协同仓最高准绳 [`DEC-005 §五`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md#L107-L112)（`relock` 换锁配套）与 PRD v3.0 r1 联审拍板口径（[`r1-20261208-tech.md`](../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r1-20261208-tech.md) `T-03`/`T-06` 及 [`r1-20261208-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r1-20261208-expert.md)）；<br>⑤ 飞书跨团队任务看板 `T-0009` 完成标准（DoD）。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、测试代码或协同仓文件；在被 `.gitignore` 忽略的 `tmp/wt-t0009`（`@ 2f2f0e3`）与 `tmp/.venv`（Python 3.12.11 预编译 wheel）隔离环境中完成，验证完毕后已立即移除 worktree 与 `tmp/.venv`：<br>1. 逐行审阅 `1fa95a9..2f2f0e3` 全部代码、迁移脚本、脚本工具、架构文档与测试用例（除视角隔离文件外共 30 个文件）；<br>2. 本地实跑 `alembic heads`（单头 `b4c5d6e7f8a9`）与 `history`、新迁移 `b4c5d6e7f8a9` SQLite `downgrade ↔ upgrade` 外键往返探针、`scripts/generate_prd_ch6_contract.py --check`、`scripts/seed_test_baseline_v09.py --env dev` dry-run、Ruff `--no-fix`（23 个变更 Python 文件）、`MediaEvidenceMeta` 契约探针，以及 **17 组核心后端/迁移/契约回归套件（`257 passed, 2 skipped, 0 failed` in 303.60s，SQLite + Mock Redis）**；<br>3. 如实标注未在本地实跑的外部环境边界：本机无运行中 Docker / MySQL 8.0（`127.0.0.1:3307` 未启动）/ Redis 服务，且无 `src/platform-web/node_modules` 与 `src/mp-app/node_modules`，故真实 MySQL 8.0 三连升降级、`compare_metadata`、3 组 MySQL 套件与双端前端 `vitest` / `vue-tsc` / `vite build` 均为源码逐行核对，未在本机重跑。 |
| **裁定结论** | **`Approve with Minor Comments` —— 0 Blocker / 2 项中优衔接加固建议（P1）/ 3 项低优建议（P2）**<br>无阻塞项。正式放行 `origin/feat/t0009-tech-debt-and-relock`（`2f2f0e3`）合入工程仓 `main`，并在飞书看板 `T-0009` 转回 `技术团队` 执行合入 `main` 及刷新协同仓 `STATUS.md` 后交由项目负责人关单。 |

---

## 一、T-0009 四大交付板块核验结论（全部 PASS）

| 板块 | 复核结论 | 核验代码与实证证据（分支 `2f2f0e3`） |
| :--- | :---: | :--- |
| **1. `4ef4d93 §5` 遗留 7 项建议清零** | **PASS** | • **#1 条件乐观锁**：`project_node/schema.py:53,60` 为提交/整改入参增可选 `expected_lock_version`；`project_node/service.py:331-365,410-439` 改用条件 `UPDATE ... WHERE id AND tenant_id AND project_id AND is_deleted=False AND node_status=预期态 AND lock_version=expected_version`＋`synchronize_session=False`，`rowcount != 1` 返 `409` 并于后段 `expire` 后重读，消除并发重复提交与重复审计。<br>• **#2 冻结企业 Owner 停用与解冻接缝**：`platform/enterprise/service.py:226-249` `unfreeze` 联合锁查 `biz_tenant_member` 与 `sys_user` 有效态（`is_deleted=False` 且 `status=0`），拦截已停用 Owner 直接解冻（`409 ENTERPRISE_OWNER_MISSING`）；`platform/user_admin/service.py:159-180` 停用用户写后新增 `NOT EXISTS ... FOR UPDATE` 复核，命中在任有效企业唯一 Owner 则显式回滚返 `409 OWNER_MUST_TRANSFER_FIRST`。<br>• **#3 `MediaEvidenceMeta` 严格校验**：`evidence_contract/schemas.py:262-266` 校验 `B304` 17 位时间戳前缀与 `B007` 本地毫秒（`format_shot_time(self.shot_at)`）严格一致；`evidence_contract/schemas.py:289-293` 对 `PHOTO/VIDEO` 移除 `file_tag is not None` 宽容条件，当 `B105` 或 `attach_tag` 非空而文件名漏带后缀时即拒收。<br>• **#4 & #7 外键收紧与单头迁移 `b4c5d6e7f8a9`**：`project_node/model.py:29,91,94` 与新迁移 `2026_12_09_1600_b4c5d6e7f8a9.py`（接续 `a3b4c5d6e7f8`）将 `biz_project_node.project_id`、`biz_project_node_review.project_id`、`biz_project_node_review.project_node_id` 统一由 `CASCADE` 改为 `RESTRICT`，并同步把 `biz_project_member_hazard.hazard_code`（`tenant/project/model.py:209`）列注释对齐为 `(01~11)`；已核对原建表迁移 `e1f2a3b4c5d6.py:157-161,219-229` 外键命名一致（最长 59 字符 `< 64`）且 `e5f6a7b8c9d0.py:201` `hazard_code` 无 `server_default`。<br>• **#5 登录续期与 4 处单测补齐**：`system/auth/service.py:726-736` `refresh_token` 遇 `user.status == 1` 先清 Redis 全部会话键并返 `401 USER_DISABLED`；`test_t0009_tech_debt_and_relock.py:257-374` 补齐 `refresh_token` 停用、WS 拦 `pwd_must_change`、`change_password` 5 错锁及租户扩展软删同名重建 409 用例。<br>• **#6 双端校验对齐 & #7 Ruff**：`platform-web/src/views/module_system/user/index.vue:751` 解绑微信改用 `inputValidator` 校验 `trim().length >= 2` 对齐后端 `WxUnbindSchema`；`mp-app/src/utils/evidenceCapture.ts:101-105` 为 `chooseImage` 降级分支补齐 `10MB` 超限拦截；23 个变更 Python 文件 Ruff `--no-fix` 全绿。 |
| **2. `.mp4`/`.pdf` 与大文件上传配置解锁** | **PASS** | • `app/config/setting.py:253-260`：`ALLOWED_EXTENSIONS` 补齐 `.pdf`、`.mp4`，`MAX_FILE_SIZE` 放宽至 `50 * 1024 * 1024`（50MB），并新增 `EVIDENCE_ALLOWED_EXTENSIONS`（`[".jpg", ".jpeg", ".mp4", ".pdf"]`）、`EVIDENCE_PHOTO_MAX_SIZE`（10MB）、`EVIDENCE_VIDEO_MAX_SIZE`（50MB）、`EVIDENCE_CHUNK_THRESHOLD`（5MB）、`EVIDENCE_CHUNK_SIZE`（2MB），同步登记至 `docs/03-architecture/dual-environment-configuration-design.md:194`。<br>• `app/utils/upload_util.py:76,194-195,235-236`：`MIME_TYPE_MAPPING` 补入 `"video/mp4": ".mp4"`，`detect_file_type` 补齐 `len >= 12 and content[4:8] == b"ftyp"` 魔数识别，`validate_file_content_type` 将 `.jpeg` 归一 `.jpg` 后比对；`test_upload_util_batch.py` 已补验证。 |
| **3. `DEC-005 §五` 项目基线 `relock` 与建项自动锁版** | **PASS** | • **建项自动锁版**：`tenant/project/service.py:85-116` 在 `create_project` 中用 `cleared_tenant_context()` 查平台最新已发布基线（`status == 1`、`is_deleted=False`，按 `published_time desc, id desc` 取首条），存在则在同事务（`commit=False`）通过 `ProjectBaselineLockService.lock(..., expected_lock_version=0)` 自动锁定并记入 `project_create` 审计；尚无已发布基线时不阻塞建项。<br>• **REST 接口挂载与闭环语义**：`api/v1/routers.py:74` 注册 `TenantBaselineRouter`（`/api/v1/tenant`），`tenant/node_ext/controller.py` 提供 4 个端点：`GET /projects/{project_id}/baseline-lock`、`GET .../available-versions`、`GET .../diff`、`POST .../relock`（均走 `OperationLogRoute`）。<br>• **快照不变与门禁**：`relock_project`（`node_ext/service.py:507-555`）经 `lock_svc.lock` 加项目行锁并拦截停工(1)/竣工(3)状态（`409 PROJECT_WRITE_FORBIDDEN_IN_STATUS`）、校验目标版本必须已发布、校验 `expected_lock_version` 防并发覆盖（`409`），写入 `project_baseline_relock` 审计（强制 `reason` `min_length=2`），且严格**仅作用于换锁后新选加节点，绝不改写存量 `biz_project_node` 行级快照**；`test_relock_api_and_auto_lock_on_project_create` 端到端实测通过。 |
| **4. `7d1261e`（`T-0008`）3 项 P1 ＋ 2 组 P2 清零** | **PASS** | • **`M-01` 双向域隔离**：`system/user/service.py:351-383`（`_set_user_roles`）禁止向在任租户成员（`biz_tenant_member.status=0`）分配平台角色（`SUPER_ADMIN`/`SUPERADMIN`/`ADMIN`/`SYSADMIN` 或含 `module_platform:*` 菜单权限，返 `403 PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN`）；`test_e_review_2026_11_25.py:36-71` 改用直接写库 `_grant_legacy_dual_role_in_db` 模拟存量双栖账号以保留纵深防御测试；`platform/node_library/controller.py:32-67` 通过路由级依赖 `require_platform_domain_only` 拦截 `tenant_id is not None` 或在职租户成员访问全 7 个端点（同时顺手将 2 处 201 `SuccessResponse` 位置参数对齐 `ResponseSchema` 护栏）。<br>• **`M-02` 脚本锁环境**：`scripts/seed_test_baseline_v09.py:300` 在 `inv._load_backend()` 前显式设 `os.environ["ENVIRONMENT"] = args.env`。<br>• **`M-03` 生产空态脱敏**：`platform-web/src/views/module_platform/node_library/index.vue:24-31,210` 通过 `import.meta.env.DEV` 仅在开发环境展示测试脚本命令与 `wdgc_supervision_test` 库名，生产空态仅保留 `G-01` 正式基线提示，并在 `node-library.spec.ts:225-238` 以 `vi.stubEnv("DEV", false)` 补测。<br>• **`L-01` & `L-02`**：`environment-isolation-and-production-initialization.md:9` 刷新单头为 `b4c5d6e7f8a9`，`scripts/data_inventory.py:13,86` 补注 `f2a3b4c5d6e7`，`node_library/index.vue:119-121` 对 `status === 2` 正确显示“已归档只读”并补测；`seed_test_baseline_v09.py:152-177` 拦截软删同名版本并聚合实际 `min_duty_role` 分布；`node_library/service.py:404-410` 对 `keyword` 转义 `\`/`%`/`_` 后传 `escape="\\"`。 |

---

## 二、非阻塞衔接标注与随行建议（0 Blocker / 2 P1 / 3 P2）

### 2.1 中优衔接加固建议（P1，2 项）

1. **`P1-01`（重点衔接标注）`relock` 权限码当前用 `project_manage` 与 B2 新增 `tenant_node_ext_manage` 的后续切换**
   - **定位**：[`node_ext/service.py:511`](../../src/backend/app/modules/tenant/node_ext/service.py#L511)（`relock_project`）、`node_ext/service.py:318-320`（`_require_read_access`）及 [`core/tenant_permission.py:34-36`](../../src/backend/app/core/tenant_permission.py#L34-L36)（`DELEGABLE_PERMISSIONS`）（前两者行号以 `2f2f0e3` 为准）。
   - **说明与衔接要求**：当前工程仓 `DELEGABLE_PERMISSIONS` 仍为第一段 4 项（`tenant_member_manage`、`tenant_admin_manage`、`project_manage`、`project_member_assign`），故 `relock_project` 在本单暂挂 `project_manage`、只读接口 `_require_read_access` 放行 `project_manage`/`project_member_assign` 及在任项目成员，在当前阶段合理可用；但按协同仓 PRD v3.0 r1 [`r1-20261208-tech.md`](../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r1-20261208-tech.md) `T-06` 与 [`r1-20261208-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r1-20261208-expert.md) 经项目负责人拍板的冻结口径，**B2 阶段落地 3 项新增租户可委托权限码（`tenant_audit_view`、`tenant_node_ext_manage`、`tenant_evidence_export`）时，必须同步完成以下衔接**：
     1. 将 `relock_project` 与即将开放的租户扩展节点管理控制器权限统一切换至 **`tenant_node_ext_manage`**（「租户扩展节点库与基线换锁」）；
     2. 在 `_require_read_access`（含基线锁查看/可用版本/差异比对）中补入 `tenant_node_ext_manage` 与 `tenant_evidence_export` 授权，并按 `T-06` 拍板收紧“仅持 `project_member_assign` 且未获项目任命的企业管理员”只读节点/基线范围；
     3. 建议后续在 `node_ext/service.py` 对应行补注 `# TODO(B2): 切至 tenant_node_ext_manage` 防止漏切。

2. **`P1-02` 双向域隔离在“角色加菜单”及跨平台控制器路由上的纵深补齐**
   - **定位**：[`system/role/service.py:177-184`](../../src/backend/app/modules/system/role/service.py#L177-L184)（`_set_role_menus`）及 `platform/node_library/controller.py:32-66`（`require_platform_domain_only`，以 `2f2f0e3` 为准）。
   - **现状与建议**：`M-01` 已在 `UserService._set_user_roles` 封堵“给在任租户成员赋平台角色”，但反向修改存量普通角色菜单（`RoleService._set_role_menus`）时，若某角色已被在任租户成员持有而运维为其追加 `module_platform:*` 菜单，仍可绕过 `_set_user_roles` 检验形成新双栖（虽非租户可触接口，不构成越权提权）；同时 `require_platform_domain_only` 目前仅挂在 `NodeLibraryRouter`。建议在 B2 期间将 `require_platform_domain_only` 提升至公共认证依赖并复用到 `EnterpriseRouter`、`PlatformUserAdminRouter`，并在 `_set_role_menus` 补齐同口径反向拦截。

### 2.2 低优建议（P2，3 项）

3. **`P2-01` `relock_project` 未传 `expected_lock_version` 并发幂等请求的重复审计边界**
   - **定位**：`node_ext/service.py:516-545`（`2f2f0e3`）。
   - **说明**：`old_lock` 在加行锁前读取；若两并发请求均不传 `expected_lock_version` 同时由 `v1` 换锁至 `v2`，后者会在 `ProjectBaselineLockService.lock` 内走并发幂等直接返回 `v2`（数据完全正确、不会二次插行），但因外层 `previous_version_id` 仍是锁前读取的 `v1`，`changed` 为 `True` 会多写 1 条 `project_baseline_relock` 审计。后续可让 `lock()` 在锁内返回状态变更标志或由前端强制传 `expected_lock_version` 消除。

4. **`P2-02` B2/B3 证据上传服务须强消费 `EVIDENCE_*` 限额与魔数硬拒**
   - **定位**：`app/config/setting.py:254-260`、`app/utils/upload_util.py:229-236`（`2f2f0e3`）。
   - **说明**：当前通用配置 `MAX_FILE_SIZE` 已放宽至 50MB 且 `UploadUtil.validate_file_content_type` 对魔数不匹配仅写 `logger.warning` 仍返回 `True`。B2/B3 新增证据专用上传服务时，须强按 `EVIDENCE_PHOTO_MAX_SIZE`（10MB）/ `EVIDENCE_VIDEO_MAX_SIZE`（50MB）/ `EVIDENCE_ALLOWED_EXTENSIONS` 校验并对魔数不匹配硬拒（400/422），同时保证通用头像/非证据接口保持各自独立小上限。

5. **`P2-03` `MediaEvidenceMeta` 反向标识缺失的契约对称性**
   - **定位**：`evidence_contract/schemas.py:289-293`（`2f2f0e3`）。
   - **说明**：本次已严查“传了 `B105`/`attach_tag` 而文件名漏后缀”必拒；反向场景（`B105=None`、`attach_tag=None` 而文件名带 `_QZ`）仍允许通过，但本地探针已实证其 `effective_tags()` 会命中 `QZ` 且 `compute_retention()` 归入 `SPECIAL_SCENE` 永久留存，不会产生误降档风险。B2 由服务端统一生成 `B304` 路径后可按需补齐双向一致校验。

---

## 三、本地独立实跑实录 vs 待外部环境边界

| 验证项 | 验证主体与环境 | 实测结果与客观边界 |
| :--- | :--- | :--- |
| **Alembic 单头与迁移历史** | **专家本地实跑**（`tmp/wt-t0009` + `tmp/.venv`） | `alembic heads` 输出 **`b4c5d6e7f8a9 (head)`**；`alembic history -r e1f2a3b4c5d6:head` 确认单链 `e1f2a3b4c5d6 -> f2a3b4c5d6e7 -> a3b4c5d6e7f8 -> b4c5d6e7f8a9`。 |
| **新迁移 `b4c5d6e7f8a9` 外键往返探针** | **专家本地实跑**（SQLite 临时库） | 执行 `mod.downgrade()` 后 3 个外键均为 `CASCADE`，再执行 `mod.upgrade()` 后全部恢复 `RESTRICT`。 |
| **B6 契约零漂移校验** | **专家本地实跑** | `python scripts/generate_prd_ch6_contract.py --check` 退出码 `0`（`生成物与 SSOT 一致`）。 |
| **测试基线脚本 dry-run** | **专家本地实跑** | `python scripts/seed_test_baseline_v09.py --env dev` 退出码 `0`（`status="dry_run"`、`read_only=true`、`planned_node_count=215`、`v_count=14`、`p_count=201`、`explicit_min_duty_role="SA"`）。 |
| **Ruff 只读静态检查** | **专家本地实跑**（`--no-fix`，`cwd=src/backend`） | 对本次全部 23 个新增/修改 `.py` 文件执行，输出 **`All checks passed!`**。 |
| **`MediaEvidenceMeta` 留存探针** | **专家本地实跑** | 构造 `B105=None`、`attach_tag=None` 且文件名含 `_QZ` 样本，实测 `effective_tags()` 为 `frozenset({AttachTag.RECTIFY_BEFORE})`、`compute_retention()` 命中 `RetentionClass.SPECIAL_SCENE`（永久留存）。 |
| **后端/迁移/契约回归（17 组套件）** | **专家本地实跑**（`tmp/.venv`，SQLite + Mock Redis） | **`257 passed, 2 skipped, 24 warnings in 303.60s`（0 failed）**：覆盖 `test_t0009_tech_debt_and_relock.py`、`test_migrations.py`、`test_evidence_contract.py`、`test_prd_contract_generator.py`、`test_upload_util_batch.py`、`test_e_review_2026_11_25.py`、`test_node_library_api.py`、`test_node_library_slice.py`、`test_seed_test_baseline_v09.py`、`test_stage1_security_hardening.py`、`test_stage2_dec005_readiness.py`、`test_tenant_identity_closure.py`、`test_tenant_platform_api.py`、`test_tenant_menu_migration.py`、`test_data_inventory.py`、`test_tenant_adr001.py`、`test_tenant_isolation.py`。 |
| **真实 MySQL 8.0 / Redis 与双端前端** | **源码直审（未在专家本机重跑）** | 本机无运行中 Docker / MySQL 8.0（`127.0.0.1:3307` down）/ Redis，且无 `src/platform-web/node_modules` 与 `src/mp-app/node_modules`；真实 MySQL 8.0 迁移往返、`compare_metadata`、3 组 MySQL 套件及前端 `vitest` / `vue-tsc` / `vite build` 均为源码与测试断言直审，未在本机实跑重演。 |

---

## 四、红线合规、合并安全性与后续动作指令

1. **红线零越权**：`1fa95a9..2f2f0e3` 全部 31 个文件均在技术团队合法维护范围，`vendor/`、工程仓 `AGENTS.md`、`docs/06-collaboration/`、`docs/02-prd/`、`docs/01-review-reports/` 及 `docs/99-session-handoff/expert/` 改动数均为 **`0`**。
2. **合并 `main` 零冲突**：`origin/feat/t0009-tech-debt-and-relock`（`2f2f0e3`）与 `main`（含本次专家复核报告及 `expert/CURRENT.md`）改动文件集合交集为 **`0`**，可直接无冲突合入 `main`。
3. **转球与收口指令**：
   - 正式放行技术团队将 `origin/feat/t0009-tech-debt-and-relock`（`2f2f0e3`）合入工程仓 `main` 并推送远端；
   - 飞书看板 `T-0009` 已转回 **`技术团队`**（状态 `进行中`），待合入 `main` 并顺带刷新协同仓 `STATUS.md` 后，将 `T-0009` 改 **`待确认关闭`** 转回 **`项目负责人`** 确认关单。
