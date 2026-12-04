# 一期底座安全加固与 `DEC-005` 结构就绪（`feat/hardening-and-dec005-prep`）第三方独立复核放行报告

| 项目 | 内容 |
| :--- | :--- |
| 复核对象 | 工程仓分支 `origin/feat/hardening-and-dec005-prep`（提交 **`97dcafc`**，基于 `main` 基线 `bf4fec0`，共 7 笔提交：`fd36f31` / `1f4a689` / `3fed149` / `6f16b6e` / `5907f9a` / `d1372c5` / `97dcafc`；合计变更 **96 个文件、`+5975 / -1717` 行**） |
| 复核依据 | ① 工程仓专项评审单 [`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](./E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)（`bf4fec0`）；<br>② 技术自验报告 `docs/05-verification/hardening-and-dec005-prep-verification-2026-12-03.md`（位于待合并分支 `97dcafc`）；<br>③ 协同仓最高准绳 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) |
| 新版 B6 契约锚点 | 版本 **`2026-12-03-dec005-v2`** ／ SSOT 指纹 **`69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`** ／ 生成物原文 SHA256 **`1de6154043a95b3c1f698794d70ed1aaada4cc6da40924b7c16b708e70d03bd9`** |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务或测试代码；在被 `.gitignore` 忽略的 `tmp/` 隔离只读 worktree 中完成：<br>1. 对照 `bf4fec0..97dcafc` 全部 96 个文件开展逐项三层代码、迁移、契约与测试断言核查；<br>2. 本地实跑 `scripts/generate_prd_ch6_contract.py --check`（退出码 `0`，零漂移）、`215/215` 条标准节点 `risk_desc` 长度实测（`25~80` 字，`>256` 为 `0`）、契约边界探针、`.venv/bin/alembic heads`（单头 `e1f2a3b4c5d6`）、Ruff 静态检查，以及 **16 组核心后端/迁移/契约回归测试（`340 passed, 2 skipped, 0 failed`〔其中契约与生成器 `66 passed`〕，SQLite + fakeredis）**；<br>3. 如实标注未在本地实跑的外部环境边界（真机 MySQL 8.0 / Redis 并发与 DDL、本机未装前端 `node_modules` 的 npm 构建与 vitest、微信小程序物理真机实拍 PoC）。 |
| **裁定结论** | **`Approve with Minor Comments` —— 0 Blocker / 7 项非阻塞随行建议；正式放行 `feat/hardening-and-dec005-prep`（`97dcafc`）合并工程仓 `main`，并放行合入 `main` 后立即逐字节覆盖协同仓新版 `RULE-03` 解锁 PRD 第 6 章。** |

---

## 一、阶段一：底座安全封窗、逻辑修复与双端联调（`S-01~S-05`、`B-01~B-05`、`§1.4 P1`、`F-01~F-02`）

| 编号 | 复核结论 | 核验代码与实证证据（分支 `97dcafc`） |
| :---: | :---: | :--- |
| **`S-01`**<br>改密暴露 / 超管保护 / 暴破键 | **PASS** | • `src/backend/app/modules/system/user/schema.py`（`UserUpdateSchema`）已彻底移除 `password` 字段，且 `UserService.update`（`system/user/service.py`）`model_dump` 显式排除 `password` 并拦截对 `target_user.is_superuser` 的通用更新（403）；<br>• `system/auth/service.py` `register_password_failure` / `check_password_lock` 改以不可变 `uid:{user_id}` 建键（`pwd_fail:uid:{id}` / `pwd_lock:uid:{id}`）；`test_stage1_security_hardening.py::test_s01_*` 实跑验证改 `username` 后 5 错锁定依然生效。 |
| **`S-02`**<br>通用重置密码接口封窗 | **PASS** | • `PUT /system/user/password/reset/{id}`（`system/user/service.py::reset_password`）已停用硬拒（403）；<br>• 统一收口至仅 `SUPERADMIN` 可用的 `POST /api/v1/platform/user-admin/{user_id}/password-reset`（`platform/user_admin/`：校验原因＋二次确认→12 位随机强密→`Cache-Control: no-store`→`pwd_must_change=True`→清锁→清全端会话→审计）。 |
| **`S-03`**<br>公网高危入口关闭与限流 | **PASS** | • `app/config/setting.py` 设 `PUBLIC_REGISTER_ENABLE = False`、`OAUTH_ENABLE = False` 默认永久关闭；`/system/user/register` 与 `/system/auth/oauth/{provider}/*` 均返回 403，且 `oauth_service.py` 同步保留/补强 `validate_redirect_uri` 域名白名单（禁通配符）与禁止自动建号；<br>• `/system/auth/wx-qrcode/generate` 已补充 `get_current_user` 鉴权与按 `auth.user.id` 计数的 Redis 固定窗口限流（60s / 10 次，超限 429）。 |
| **`S-04`**<br>操作日志脱敏 JWT 与落库 | **PASS** | • `app/core/router_class.py`（`OperationLogRoute`）新增 `_SENSITIVE_AUTH_PATHS`（覆盖 `/system/auth/login`、`/token/refresh`、`/logout`、`/wx-*`、`/system/user/password/`、`/platform/user-admin/`）与 `_JWT_REGEX`，对顶层裸字符串请求体及嵌套字段脱敏，不记录 `Authorization` 头，并在 `handle()` 请求事务退出后异步独立落库；<br>• `test_stage1_security_hardening.py::test_s04_syslog_redacts_refresh_and_logout_jwt` 实跑验证刷新与登出后 `sys_log` 不含明文 JWT 片段。 |
| **`S-05`**<br>Token / 登出 / WS / 并发防暴破 / 端型锁 | **PASS** | • `app/core/dependencies.py::_authenticate` 默认校验 Access JWT `exp` 与 Redis `ACCESS_TOKEN:{sid}` 一致性；`/logout` 使用专用依赖 `get_current_user_for_logout`（允许超 2h Access Token 退出）并校验 `expected_session_id` 防跨会话 IDOR 踢人；<br>• `websocket_authenticate` 已传入 `request_path` 同步拦截 `pwd_must_change`（403 `PASSWORD_MUST_CHANGE`）；<br>• `UserService.change_password` 接入账号级 5 错锁，`register_password_failure` 改为 Redis `INCR` + `ttl == -1` 补设 `EXPIRE`；<br>• `/system/auth/login` 强制传 `forced_login_type="pc"`，阻断客户端伪造 `login_type="mp"` 窃取 30 天移动端会话上限。 |
| **`B-01`**<br>租户列表与项目成员权限纠偏 | **PASS** | • `tenant/member/service.py::list_members` 收紧为 `require_any_permission(..., {"tenant_member_manage", "tenant_admin_manage", "project_member_assign"})`，拦截普通 `SA`/`SP`/`SZ`；<br>• `tenant/project/service.py::list_projects` 对拥有 `project_manage`/`project_member_assign` 者返回本企全量项目，其余成员仅返回当前 `status == 0` 在任项目；`list_project_members` 放行 `Owner` 与 `project_member_assign` 管理员，解除 `P-TEN-05` 死锁。 |
| **`B-02`**<br>冻结清会话范围与提交时机 | **PASS** | • `platform/enterprise/service.py::_collect_active_tenant_user_ids` 仅查 `status == 0` 且 `is_deleted == False` 的在任成员；<br>• `freeze`、开通 `create`、`bind`、`disable`、`reinstate_owner`、`transfer` 全部将 Redis 会话清退移至 `await self.db.commit()` 成功之后；实跑验证 A 企冻结不误踢已跳槽至 B 企的离职员工。 |
| **`B-03`**<br>防低权管理员撤销高权管理员 | **PASS** | • `tenant/member/service.py::revoke_admin` 在锁定目标成员与 `Owner` 行后重算操作者 `scope`，非 `Owner` 操作者无权撤销持有超出自身权限集的管理员（403 `EX-02` / `ADMIN_SCOPE_EXCEEDED`），与 `_grant_admin` 同口径。 |
| **`B-04`**<br>平台账号隔离、上下文清理与软删释号 | **PASS** | • `platform/member/service.py::ensure_not_platform_account` 覆盖 `is_superuser` 及 `SUPER_ADMIN`/`SUPERADMIN`/`ADMIN`/`SYSADMIN` 与 `module_platform:*` 菜单角色（403 `PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN`），接入开通、补绑、租户建员、双方复职、移交及补设解冻全入口；<br>• `_authenticate` 对 `/platform/` 与 `/system/` 路由跳过租户上下文注入并配合 `cleared_tenant_context()`；<br>• `UserService.delete` 软删用户时归档 `username=del_{uid}_{ts}`、`mobile=None` 释号，同步清理成员/Admin/项目任命/微信绑定，commit 后清退会话；`biz_tenant_member.user_id` 外键收紧为 `ON DELETE RESTRICT`。 |
| **`B-05`**<br>节点库并发锁版与事务边界 | **PASS** | • `platform/node_library/service.py::_require_draft` 对草稿版本行加 `with_for_update()`（SQLite 写锁模拟），`publish_version` 仅计 `status == 0` 启用行；<br>• `tenant/node_ext/service.py::create_extension` 按 `(tenant_id, node_code)` 全表查重覆盖已软删行（含 `begin_nested()` 兜底）；`ProjectBaselineLockService.lock` 去除内层 `db.rollback()`，改为 `begin_nested()` 与可选 `commit` 参数适配外层托管事务。 |
| **`§1.4 P1`**<br>第一段顺手并修 5 项 | **PASS** | ① `CoreUserSchema`（`CurrentUserOutSchema` 基类）补齐 `pwd_must_change`，`error_codes.py` 补齐 `USER_DISABLED`/`ENTERPRISE_FROZEN`；<br>② 补齐 `enterprise_freeze`/`enterprise_unfreeze`/`member_create`/`admin_grant`/`admin_perm_update`/`admin_revoke`/`project_create`/`project_update`/`project_status_change`/`appointment_assign`/`appointment_disable` 等审计写入；<br>③ `UserService.batch_import` 更新已有用户不再覆写密码并拦截超管；<br>④ `export_list` 接入 `mask_mobile` 脱敏并修正性别字典 `0:男/1:女/其他:未知`；<br>⑤ 登录不存在账号走哑哈希防时序枚举统一返 `401 "账号或密码错误"`，多处 `IntegrityError` 已改用 `begin_nested()` `SAVEPOINT`。 |
| **`F-01~F-02`**<br>双端联调断裂修复 | **PASS** | • **`platform-web`**：`enterprise.ts` 与 `enterprise/index.vue` 补齐 `disableMember(reason, confirm)`、`transferOwner(password)`、`bindMember(reason)` 并落地冻结释放、受控复职及 `ENTERPRISE_OWNER_MISSING` 引导「补设拥有者并解冻」弹窗；新增 `userAdmin.ts`，`user/index.vue` 接入受控重置密码（一次性密码弹窗＋复制）与解绑微信；`login/index.vue` 与 `FaLoginAccountForm.vue` 清理硬编码 `super/123456` 与注册/OAuth/短信入口。<br>• **`mp-app`**：`http/adapters/alova.ts` 放行 `200~299`（解锁 `201 Created`）、透传 `error_code`、修正 `Content-Type` 键名；`auth.ts`/`useWxLogin.ts`/`pages/login/index.vue` 补齐 `wxPhoneLogin(login_code)`、`wxBind` 与 `WX_OPENID_UNBOUND` 账密绑定弹窗，密码长度放宽至 `6~32` 位并清理注册/OAuth；`mine/index.vue` 改密成功清缓存 `reLaunch` 登录页；`profile/index.vue` 省略 `mobile` 且空邮箱传 `null`。 |

---

## 二、阶段二：`DEC-005` 结构就绪、B6 契约重建与预研（`D-01~D-05`）

| 编号 | 复核结论 | 核验代码与实证证据（分支 `97dcafc`） |
| :---: | :---: | :--- |
| **`D-01`**<br>工号/项目四态/账号治理 | **PASS** | • 新增单头 Alembic 迁移 `src/backend/app/alembic/versions/2026_12_03_1500_e1f2a3b4c5d6.py`（接续 `d0e1f2a3b4c5`），完成历史空 `emp_no` 回填＋重号拦截＋`NOT NULL`＋`(tenant_id, emp_no)` 唯一约束（SQLite 重建时正确拆建 `active_user_guard`）；<br>• `generate_tenant_emp_no` 自动生成 `EMP-{HEX8}`（查重覆盖停用/软删行），复职沿用原号；`AdminAccountSchema` 支持仅填手机号自动沿用手机号作登录名；<br>• `project_code` 自动生成 `PRJ-YYYY-{HEX8}`（`ProjectUpdateSchema` 不含 `project_code` 建后锁定），新增 `project_record_no`（可空不限格式）与 `actual_start_date`/`actual_completion_date`；项目四态（`0:在监/1:已停工/2:筹备中/3:已竣工`）创建仅允许 `0/2`，转 `已竣工` 必验竣工日 `>=` 开工日，`已竣工` 不可逆（`409 PROJECT_COMPLETED_IRREVERSIBLE`），`已停工/已竣工` 拦截任命/节点/锁版写操作；<br>• 新增 `/platform/user-admin/{id}/wx-unbind`（仅清 `mp` 会话）与 `/{id}/status`（拦截在任有效企业唯一 Owner `409 OWNER_MUST_TRANSFER_FIRST`）。 |
| **`D-02`**<br>`min_duty_role` 与 `biz_project_node` | **PASS** | • `plat_standard_node` 与 `biz_tenant_node_ext` 新增手标可空字段 `min_duty_role`（`SA`/`SP`/`SZ`，严禁代码推导；未标注节点实例化拒绝 `409 NODE_DUTY_ROLE_UNLABELED`）；<br>• 新增 `app/modules/tenant/project_node/` 完整模块（`biz_project_node` 与 `biz_project_node_review`），支持按 `site_part` 同节点多次添加；添加与留证双重校验 `can_role_satisfy_duty`（`SZ >= SP >= SA`）＋`SP` 危大范围（`403 NODE_DUTY_ROLE_FORBIDDEN`），拦截未任职企业 Owner/Admin；极简四态（`pending` → `closed_normal` / `pending_rectify` → `closed_rectified`）无审批打回流；总监批注限 `SZ`，停工/竣工仍允许且不改写节点状态。 |
| **`D-03`**<br>`evidence_contract/` 8 项重构与 B6 重建 | **PASS** | 全面对照 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) 核验无误：<br>1. 删除 `MONITOR_RAW` / `monitor_raw` 本地 90 天代码分支，保留云端四档；<br>2. `PROJECT_CODE_PATTERN` 放宽为全国通用 `^[A-Z0-9](?:[A-Z0-9]|-(?=[A-Z0-9])){2,31}$`；<br>3. `DOC_NO_PATTERN` 放开点号 `.`（显式拦截 `..`/尾点），`MediaKind.PAPER` 调整为 `.JPG` 翻拍为主并兼容 `.pdf`；<br>4. `B010` 放宽至 `1~256` 字（实测 `215/215` 标准节点 `risk_desc` `25~80` 字全通过）；<br>5. 解锁 `P` 类在标记隐患/险情/应急/事故（`_QZ`/`_GZ`/`_HW`/`_YJ`/`_JC` 或事故/00 场景）上传 `.MP4`；<br>6. 补齐 `attach_tag`/`is_accident`/`nonlist_scene` 留存引擎映射，`ROUTINE_P` 四档全置 `auto_delete_forbidden=True`（同步校验 `node_library/service.py`），`00_非清单影像` 强制入 `SPECIAL_SCENE` 防误降档；<br>7. 文件名时间戳升级为 17 位本地毫秒＋可选 `-NN` 防撞序号，修复 `build_*_relpath("00")` 显式抛 `NamingError` 不再 `KeyError`，`B105` 统一支持 `"无"`/`""`/`None`，`_normalize_utc_ms` 截断归一毫秒兼容 `datetime.now(UTC)`；<br>8. B6 第 6.6 节补全 `SUPERADMIN` 与获授权 `SYSADMIN`。生成器 `--check` 零漂移。 |
| **`D-04`**<br>小程序实拍参数与边界 | **PASS（含诚实边界）** | • `src/mp-app/src/utils/evidenceCapture.ts` 锁死 `sourceType: ['camera']`、录像钳制 `3~60s`（推荐 `30s`）、照片 `10MB`/视频 `50MB`/分片阈值 `5MB`（`2MB` 分片）；`manifest.config.ts` 声明 `scope.userLocation`；`deploy/dev/nginx.conf` `/api/` 放宽至 `100m`/`180s`/关闭缓冲；<br>• 技术自验报告第 3 节已诚实披露原生上传配置 `MAX_FILE_SIZE = 10MB` 与未放行 `.mp4`（B2/B3 必改阻塞点）及尚未真机实测的边界。 |
| **`D-05`**<br>过期文档清理 | **PASS** | 根目录 `README.md`、`docs/README.md` 已刷新至 `DEC-005` 与双仓权威索引；`system-architecture-design.md` 顶部已加历史档案警示横幅；`dual-environment-configuration-design.md` 已补充门禁与限流配置变量说明。 |

---

## 三、本地独立实跑实录 vs 待外部环境复验边界

| 验证项 | 验证主体与环境 | 实测结果与客观边界 |
| :--- | :--- | :--- |
| **B6 契约零漂移校验** | **专家本地实跑** | `scripts/generate_prd_ch6_contract.py --check` 退出码 `0`（版本 `2026-12-03-dec005-v2`、SSOT 指纹 `69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`、生成物 SHA256 `1de6154043a95b3c1f698794d70ed1aaada4cc6da40924b7c16b708e70d03bd9`）。 |
| **215 标准节点 `risk_desc` 实测** | **专家本地实跑** | `215/215` 条 `risk_desc` 长度最小 `25` 字、最大 `80` 字、`>256` 字 `0` 条；新版 B6 文档扫描无 `MONITOR_RAW`/`^TJ-`/`2026-12-01-d1`/`本地90天` 残留。 |
| **Alembic 单头检查** | **专家本地实跑** | `.venv/bin/alembic heads` 返回 **`e1f2a3b4c5d6 (head)`**；`test_migrations.py` 确认自举库与元数据零漂移；`test_stage2_dec005_readiness.py` 验证空 `emp_no` 回填＋`active_user_guard` 重建＋`downgrade` 闭环通过。 |
| **后端与契约核心回归（16 组套件）** | **专家本地实跑**（`tmp/` 隔离 `.venv`，SQLite + fakeredis） | **`340 passed, 2 skipped, 0 failed`**（覆盖 `test_stage1_security_hardening`、`test_stage2_dec005_readiness`、`test_evidence_contract`＋`test_prd_contract_generator` **66 passed**、`test_migrations`、`test_node_library_slice`、`test_tenant_identity_closure`、`test_tenant_adr001`、`test_tenant_isolation`、`test_tenant_platform_api`、`test_user_*`、`test_oauth_helpers`、`test_e_review_2026_11_25`、`test_input_domain_boundaries`）。 |
| **Ruff 静态代码检查** | **专家本地实跑** | 新增核心测试（`test_stage1_security_hardening.py`、`test_stage2_dec005_readiness.py`、`test_evidence_contract.py`、`test_prd_contract_generator.py`）`All checks passed!`；全仓 171 项债务与技术自验报告一致，本次新增文件中仅 `2026_12_03_1500_e1f2a3b4c5d6.py` 第 14~15 行存在 1 处 `I001` 导入排序提示。 |
| **真实 MySQL 8.0 / Redis 并发与 DDL** | **待 MySQL 环境复验** | 本机无运行中 MySQL/Redis 及 Docker；SQLite 跳过 2 条行锁用例及 `test_identity_closure_mysql.py`、`test_node_library_mysql.py`、`test_tenant_mysql_round2.py`（已代码核对前序迁移外键名 `fk_biz_tenant_member_user_id_sys_user` 与 `e1f2a3b4c5d6.py` 一致）。 |
| **双端前端单测与构建** | **源码直审＋核对自验** | 本机未安装前端 `node_modules`，未重跑 vitest/build；已逐行核对 `platform-web` / `mp-app` 全部改动及单元测试更新（与技术自验实录 `vitest 6 passed (51 tests)`、`vue-tsc`、`vite/mp-weixin/h5 build` 一致）。 |
| **微信小程序物理真机实拍（`D-04`）** | **待 B2/B3 真机 PoC 补测** | 真机多机型 30s/60s 成片码率与压缩率、纸质单据翻拍清晰度、相机/麦克风授权与弱网断点续传均待物理真机实测。 |
| **环境附注** | 本机实操记录 | Intel macOS 无 Rust 编译器时，`uv.lock` 中的 `cryptography==50.0.0`/`bcrypt==5.1.0` 会触发源码编译阻塞（Linux 容器/Apple Silicon 无此问题）；本次评审仅在 `tmp/` 隔离 `.venv` 中使用预编译 wheel 完成验证并在收尾彻底清理。 |

---

## 四、红线合规与合并 `main` 安全性核验

1. **红线零越权**：`96` 个改动文件全数位于技术侧合法范围，`vendor/`、工程仓 `AGENTS.md`、`docs/06-collaboration/` 与 `docs/99-session-handoff/expert/` 改动数均为 **`0`**。
2. **合并 `main` 零冲突**：`bf4fec0..origin/main`（`070ffb0`）与 `bf4fec0..origin/feat/hardening-and-dec005-prep`（`97dcafc`）改动文件集合交集为 **`0`**，可直接无冲突合入 `main`。

---

## 五、非阻塞随行改进建议（共 7 项，不阻断本次合并与 `RULE-03` 覆盖）

### 5.1 中优建议（建议 B2/B3 证据上传落库前顺手修齐，4 项）

1. **`biz_project_node` 并发状态流转消费 `lock_version`**：[`project_node/service.py`](../../src/backend/app/modules/tenant/project_node/service.py#L331-L393) 中 `submit_project_node` 与 `rectify_close_project_node` 目前仅对 `node.lock_version += 1` 内存自增，未结合行锁或条件更新（`WHERE id=:id AND node_status=:expected AND lock_version=:v`），并发双提交存在重复审计风险。建议 B2/B3 挂接证据上传时补齐条件乐观锁（`rowcount != 1` 返 `409`）。
2. **冻结企业 Owner 停用后再解冻的接缝保护**：[`PlatformUserAdminService.change_user_status`](../../src/backend/app/modules/platform/user_admin/service.py#L134-L153) 仅拦截启用中企业（`e.status = 1`）的唯一 Owner（且缺少类似 `UserService` 的写后 `NOT EXISTS` 复核）；同时 [`EnterpriseService.unfreeze`](../../src/backend/app/modules/platform/enterprise/service.py#L218-L225) 解冻时仅查 `biz_tenant_owner` 行存在而未校验该 Owner 对应的 `sys_user.status == 0` 与 `member.status == 0`。若冻结企业期间先全站停用了 Owner 账号再执行普通解冻，将产生启用中无可用 Owner 的企业。建议在 `unfreeze` 中校验 Owner 账号及成员有效态，并在 `change_user_status` 补齐写后复核。
3. **`MediaEvidenceMeta` 两处 `B304` 细粒度交叉校验收严（本地探针实证，不影响 B6 文本与留存定档）**：
   - [`evidence_contract/schemas.py`](../../src/backend/evidence_contract/schemas.py#L232-L263) 目前仅校验 `B304` 日期目录与 `B007` 本地日期一致，未核对文件名 `yyyyMMddHHmmssSSS` 时分秒毫秒与 `B007` 一致；
   - [`evidence_contract/schemas.py`](../../src/backend/evidence_contract/schemas.py#L283-L286) 因附加了 `and file_tag is not None`，当 `B105="QZ"` 而 `B304` 文件名漏带 `_QZ` 时未拦报错（虽 `effective_tags()` 仍正确命中 `special_scene` 永久留存、不会误降档，但与“B105 与文件名附加标识一致”口径略松）。建议 B2/B3 接入正式上传校验前收严。
4. **`biz_project_node` / `biz_project_node_review` 外键级联策略评估**：[`project_node/model.py`](../../src/backend/app/modules/tenant/project_node/model.py#L28-L95) 中 `project_id` / `project_node_id` 设为 `ondelete="CASCADE"`，与项目不支持物理删除及 `biz_tenant_member`/`biz_project_member` 统一收紧为 `RESTRICT` 防误删口径不同，建议评估改 `RESTRICT`。

### 5.2 低优建议（3 项）

5. **补齐 3 处回归单测与 `refresh_token` 错误码统一**：补充 `websocket_authenticate` 拦截 `pwd_must_change`、`UserService.change_password` 5 错锁定及扩展节点软删同名 409 回归用例；[`LoginService.refresh_token`](../../src/backend/app/modules/system/auth/service.py#L725-L726) `user.status == 1` 分支建议补齐 `code=RET.UNAUTHORIZED.code, error_code=error_codes.USER_DISABLED` 并清退会话。
6. **双端细节与权限口径对齐提醒**：[`platform-web/src/views/module_system/user/index.vue`](../../src/platform-web/src/views/module_system/user/index.vue#L743-L760) 解绑微信输入框 `inputPattern: /\S+/` 允许 1 字符而后端 `WxUnbindSchema` 要求 `min_length=2`（后端 422 兜底，可顺手统一前端正则）；[`mp-app/src/utils/evidenceCapture.ts`](../../src/mp-app/src/utils/evidenceCapture.ts#L90-L105) `uni.chooseImage` 降级分支建议补齐 `10MB` 超限拦截；需知会产品 `/system/auth/login` 按 `S-05` 强锁 `pc` 档位（小程序走账密登录时同样适用 7 天会话上限，微信登录仍走 14d/30d）；后续 B1/B2 演进时对齐协同仓 `RULE-01 v1.2` 第 5 项“企业审计日志查询”可委托权限及 `revoke_admin` `EX-04` 踢会话口径。
7. **代码风格微瑕**：[`2026_12_03_1500_e1f2a3b4c5d6.py`](../../src/backend/app/alembic/versions/2026_12_03_1500_e1f2a3b4c5d6.py#L14-L15) 第 14~15 行存在 1 处 `ruff I001` 导入排序提示（技术团队合并前可顺手调整，亦不阻断合并）；[`tenant/project/model.py`](../../src/backend/app/modules/tenant/project/model.py#L80) 列注释仍留 `(01~12)`（校验代码已严控 `01~11`），择机顺带更正。

---

## 六、后续双仓衔接指令（放行动作）

1. **工程仓合并 `main`**：正式放行技术团队将 `origin/feat/hardening-and-dec005-prep`（`97dcafc`）合并至 `main`（合并前如仅顺手修复 `e1f2a3b4c5d6.py` 1 处 `I001` 导入排序，无逻辑改动无需再审）。
2. **协同仓覆盖新版 `RULE-03`**：合并进 `main` 后，由第三方专家评审团队（或技术团队）按 `main` 定稿版 [`docs/07-contracts/prd-v3-ch6-evidence-contract.md`](../07-contracts/prd-v3-ch6-evidence-contract.md)（`2026-12-03-dec005-v2`）逐字节覆盖协同仓 [`03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) 并刷新协同仓 `STATUS.md`，正式解锁产品原样嵌入 `00-prd-v3.0-master.md` 第 6 章。
3. **CI / MySQL 复验提醒**：`main` 合入后请在具备 Docker / MySQL 8.0 的环境中补跑 `test_identity_closure_mysql.py`、`test_node_library_mysql.py`、`test_tenant_mysql_round2.py` 与 `alembic upgrade head`。
