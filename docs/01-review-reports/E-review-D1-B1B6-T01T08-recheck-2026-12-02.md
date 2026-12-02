# D1 / DEC-004 与 `feat/t01-auth-d1-b1-b6` 分支第三方快速复验报告（`C1~C4` / `M1~M4` 合并门禁 · 2026-12-02）

| 项目 | 内容 |
| :--- | :--- |
| 复验对象 | 工程仓分支 `origin/feat/t01-auth-d1-b1-b6` 修复提交 **`2d3e8ea`**（`[技术] 修复D1与身份闭环复审阻塞项C1~C4并清扫M1~M4`；相对初审提交 `c44fb2a` 变更 **27 个文件、`+975 / -82` 行**；相对分叉基线 `6624d0e` 共变更 **73 个文件、`+7876 / -331` 行**，完整覆盖 D1/B1/B6＋`T-01~T-04/T-08`＋本轮整改） |
| 复验依据 | ① [`E-review-D1-B1B6-T01T08-2026-12-02.md`](./E-review-D1-B1B6-T01T08-2026-12-02.md)（`3a9940b`，初审 `C1~C4` 阻塞项与 `M1~M4` 建议项）；<br>② 项目负责人 2026-12-02 拍板口径：`C4` 微信手机号登录收紧采用**选项 A**；PRD 第二段解锁采用**方案 1（零返工）**；<br>③ 协同仓权威口径 `DEC-001`~`DEC-004`、`r1-20261201-tech.md` 与 `r1-20261201-expert.md` |
| 复验方式与透明边界 | 本机无 Docker 与 `fastapi`/`alembic` 完整运行环境，未在本地执行真实 MySQL/Redis 及 FastAPI `TestClient` 集成套件。本次第三方独立复验严格执行：<br>1. `git diff c44fb2a..2d3e8ea` 全部 27 个文件逐行代码与测试断言走查；<br>2. 只读隔离归档目录实跑 `scripts/generate_prd_ch6_contract.py --check` 与 `pytest -q --noconftest test_evidence_contract.py test_prd_contract_generator.py`（**62 passed**）；<br>3. 本机 SQLAlchemy 2.0.41（SQLite/PostgreSQL/MySQL 三方言编译）、PyJWT 2.10.1＋Pydantic 2.11.7（精确复刻 `JWTPayloadSchema` 碰撞与兼容性实测）及 AST 解析 Alembic 全部迁移文件验证 DAG 单头；<br>4. 全仓 `git grep` 扫描与 `main`（`3a9940b`）合并冲突预判。需要 MySQL/FastAPI 运行时的全量集成结果按实标注为“技术侧提请自报”。 |
| **裁定结论** | **`Approve（快速复验通过）—— 0 Blocker / 0 Major；正式放行 `feat/t01-auth-d1-b1-b6`（`2d3e8ea`）合并 `main`** |

---

## 一、阻塞项 `C1~C4` 逐项复验（4/4 PASS）

| 编号 | 复验结论 | 核验代码与实证证据（`origin/feat/t01-auth-d1-b1-b6` · `2d3e8ea`） |
| :---: | :---: | :--- |
| **`C1`**<br>MySQL `FILTER (WHERE)` 语法报错与 B1 真实 MySQL 回归补缺 | **PASS** | • **代码修复**：[`src/backend/app/modules/platform/node_library/service.py`](../../src/backend/app/modules/platform/node_library/service.py#L188-L196)（`L192`）已将 PostgreSQL 专属 `.filter(...)` 替换为三方言通用的 `func.coalesce(func.sum(case((PlatStandardNodeModel.capture_mode == "V", 1), else_=0)), 0)`。<br>• **全仓清扫与本机方言实测**：`git grep '\.filter(' 2d3e8ea -- src/backend/app/` 返回**零命中**；本机 SQLAlchemy 2.0.41 编译该条件计数表达式验证 SQLite / PostgreSQL / MySQL 三方言均无 `FILTER` 子句（`has_FILTER=False`）。<br>• **MySQL 回归补齐**：新增 [`src/backend/tests/test_node_library_mysql.py`](../../src/backend/tests/test_node_library_mysql.py)（2 个异步用例：`test_mysql_b1_publish_lock_assemble_and_same_second_relock` 与 `test_mysql_b1_concurrent_relock_single_winner`），完整覆盖真实 MySQL 8.0 下 215 条节点 JSON 导入发布（断言 `node_count=215, v_count=14, p_count=201`）、租户扩展装配、同秒 `v1→v2→v1` 重锁、旧 `expected_lock_version` 被拒 `409` 及并发重锁仅一成一 `409`。 |
| **`C2`**<br>成员初始密码明文落入操作日志 | **PASS** | • **代码修复**：[`src/backend/app/core/router_class.py`](../../src/backend/app/core/router_class.py#L22-L23)（`L23`）已将 `"initial_password"` 补入 `_SENSITIVE_KEYS` 脱敏集合（与既有 `"admin_initial_password"`、`"new_password"` 并列）。<br>• **回归断言**：[`src/backend/tests/test_tenant_identity_closure.py`](../../src/backend/tests/test_tenant_identity_closure.py) 强化 `test_initial_password_response_no_store_and_must_change`，测试中显式开启 `settings.OPERATION_RECORD_METHOD` 后直查数据库 `sys_operation_log.response_json`，验证租户新增成员响应与日志均无明文密码且敏感字段脱敏为 `"******"`。 |
| **`C3`**<br>同秒 Refresh Token 碰撞导致轮换与重放检测失效 | **PASS** | • **代码修复**：[`src/backend/app/core/base_schema.py`](../../src/backend/app/core/base_schema.py#L111) 已在 `JWTPayloadSchema` 增加默认随机 `jti: str = Field(default_factory=lambda: uuid.uuid4().hex)`。<br>• **本机实测验证**：按 `2d3e8ea` 的 `JWTPayloadSchema` 定义在 PyJWT 2.10.1＋Pydantic 2.11.7 实跑：相同 `sub`/`is_refresh`/`exp` 连续签发双令牌 **`tok1 != tok2` 为 `True`**；同时构造无 `jti` 的旧格式 JWT 解码回填 32 位随机 `jti`，确认平滑兼容历史有效令牌。<br>• **回归测试**：[`src/backend/tests/test_auth_tokens.py`](../../src/backend/tests/test_auth_tokens.py) 新增 `test_jwt_payload_jti_prevents_same_exp_token_collision`；[`src/backend/tests/test_tenant_identity_closure.py`](../../src/backend/tests/test_tenant_identity_closure.py) 新增 `test_refresh_token_same_second_and_cross_time_rotation`（覆盖同秒连续刷新及 `2h`/`24h`/`20d` 窗口，断言新旧 `refresh_token` 与 `jti` 均不同且重放旧令牌触发会话撤销与 `401`）。 |
| **`C4`**<br>微信手机号登录接管高危与限流/并发冲突（按**选项 A**） | **PASS** | • **选项 A 强制绑定核验**：[`src/backend/app/modules/system/auth/schema.py`](../../src/backend/app/modules/system/auth/schema.py#L55-L59)（`WxPhoneLoginSchema`）强制必填 `login_code`；[`controller.py`](../../src/backend/app/modules/system/auth/controller.py#L173-L186) 透传 `login_code`；[`wx_mini_service.py`](../../src/backend/app/modules/system/auth/wx_mini_service.py#L320-L378)（`get_wx_phone_login_user`）与 `wx_mini_phone_login`（`L545`）先以 `code2session(login_code)` 换取 `openid`，强制核验 `sys_user_wx_binding` 中存在记录且 `binding.user_id == user.id`：<br>  - 缺 `login_code` → `422`；未注册手机号 → `403 WX_USER_NOT_REGISTERED`；<br>  - `openid` 未绑定（含普通成员与 `SZ` 总监等持有签发权角色）→ **`403 WX_OPENID_UNBOUND`**；<br>  - `openid` 已绑定他人却传他人手机号 → **`409 WX_OPENID_CONFLICT`**；4 类管理高权角色维持 `403` 拦截。<br>• **限流与并发冲突翻译**：`wx_mini_login`（`L530`）、`wx_mini_phone_login`（`L559`）与 `bind_wx_openid`（`L408`）均在调微信上游 API 前接入 `LoginService._check_login_rate_limit`；`bind_wx_openid`（`L461-L502`）捕获 `IntegrityError` 回滚并映射稳定 `409`（`WX_OPENID_CONFLICT` / `WX_USER_ALREADY_BOUND`），同时保留同人同 `openid` 幂等。<br>• **回归测试**：`test_tenant_identity_closure.py::test_wx_phone_login_fail_closed` 与 [`src/backend/tests/test_wx_mini_service.py`](../../src/backend/tests/test_wx_mini_service.py) 新增 `test_wx_login_and_phone_login_enforce_rate_limit`、`test_bind_wx_openid_translates_integrity_error_to_409`。 |

---

## 二、中风险项 `M1~M4` 与附带修复复验（4/4 PASS + 1 附带修复 PASS）

| 编号 | 复验结论 | 核验代码与实证证据（`2d3e8ea`） |
| :---: | :---: | :--- |
| **`M1`**<br>专监危大类别废弃 `12` 类清理 | **PASS** | [`src/backend/app/core/tenant_permission.py`](../../src/backend/app/core/tenant_permission.py#L43) 已将 `HAZARD_CODES` 改为直接从 `evidence_contract.CATEGORY_CODES`（`01~11`）派生；[`tenant/project/schema.py`](../../src/backend/app/modules/tenant/project/schema.py#L33-L44) 字段描述与 [`tenant/project/model.py`](../../src/backend/app/modules/tenant/project/model.py#L58) 类文档同步更新为 `01~11`（注：`model.py:69` 列级 `comment` 字符串尚留 `"01~12"` 文字注释，不参与运行校验，留待下轮迁移顺带修订即可）。`test_tenant_identity_closure.py::test_hazard_codes_single_source_rejects_obsolete_12` 已断言传入 `["12"]` 返 `403`。 |
| **`M2`**<br>项目换锁并发检测脱离壁钟精度 | **PASS** | [`src/backend/app/modules/tenant/node_ext/model.py`](../../src/backend/app/modules/tenant/node_ext/model.py#L55-L68) 新增整数 `lock_version` 与联合唯一约束 `uq_biz_project_baseline_lock_project_version (project_id, lock_version)`；新增迁移 [`2026_12_02_1130_d0e1f2a3b4c5.py`](../../src/backend/app/alembic/versions/2026_12_02_1130_d0e1f2a3b4c5.py)（`down_revision = "c9d0e1f2a3b4"`）；[`tenant/node_ext/service.py`](../../src/backend/app/modules/tenant/node_ext/service.py#L159-L173) 改用项目行锁＋显式 `expected_lock_version` 乐观锁替代 `locked_time >= started_at` 壁钟比较。`test_node_library_slice.py` 与 `test_node_library_mysql.py` 均已验证同秒重锁与并发冲突。 |
| **`M3`**<br>冻结企业复职错误码纠偏 | **PASS** | [`src/backend/app/common/error_codes.py`](../../src/backend/app/common/error_codes.py#L13) 新增 `ENTERPRISE_NOT_ACTIVE`；[`platform/member/service.py`](../../src/backend/app/modules/platform/member/service.py#L725) 在企业非启用状态下拦截常规复职时返回该错误码，`test_tenant_identity_closure.py` 已显式断言。 |
| **`M4`**<br>3 处契约防呆与旧路由对齐 | **PASS** | ① [`evidence_contract/retention.py`](../../src/backend/evidence_contract/retention.py#L116-L117) 校验 `stage_code in STAGE_CODES`，非法值抛 `ValueError`（`test_evidence_contract.py` 已补验证）；<br>② [`platform/member/service.py`](../../src/backend/app/modules/platform/member/service.py#L762,L861) 与 [`tenant/member/service.py`](../../src/backend/app/modules/tenant/member/service.py#L187) 复职路径防御性调用 `revoke_member_current_grants` 清除历史残留高权/任命（补 `test_reinstate_defensively_revokes_legacy_residual_grants`）；<br>③ [`system/user/service.py`](../../src/backend/app/modules/system/user/service.py#L399-L464) 修复 `register` 先按明文构造校验 schema、传入 `email` 再哈希落库；对齐 `PUT /system/user/password/reset/{id}`（`pwd_must_change=True`、清会话、清锁、`plat_identity_audit`），补 [`test_user_password_service.py`](../../src/backend/tests/test_user_password_service.py) 与 `test_legacy_system_user_password_reset_aligned`。<br>• **附带有效修复**：[`system/user/crud.py`](../../src/backend/app/modules/system/user/crud.py#L58-L68) `change_password` 改为传 `data={"password": password_hash}` 字典，避免 ~60~100 位 bcrypt 哈希撞上 `UserUpdateSchema.password` 的 `max_length=32` 校验上限。 |

---

## 三、独立边界、红线与合并安全性核验

1. **契约与纯 Python 套件本机实测（`2d3e8ea` 只读归档）**：
   - `scripts/generate_prd_ch6_contract.py --check`：返回码 **`0`**，输出 `生成物与 SSOT 一致`，SSOT 指纹保持 **`e499750f9e3a0299555a4858ffb26caeb72ae99df7b9a93038d3b5ca8c872c88`**（零漂移）。
   - `pytest -q --noconftest src/backend/tests/test_evidence_contract.py src/backend/tests/test_prd_contract_generator.py`（跳过需 `fastapi` 的 `conftest.py`）：**`62 passed in 0.45s`**。
2. **Alembic 迁移链与红线核验**：
   - AST 解析 `2d3e8ea` 下全部 10 个迁移脚本的 `revision` / `down_revision`：全仓保持**单一 head `['d0e1f2a3b4c5']`**（`d0e1f2a3b4c5 -> c9d0e1f2a3b4 -> (a7b8c9d0e1f2, b7c8d9e0f1a2)`）。
   - `git diff --name-only 6624d0e..2d3e8ea -- vendor/ AGENTS.md .workbuddy-ai/` 返回空：`vendor/`、工程仓 `AGENTS.md` 与 `.workbuddy-ai/` **零改动**。
3. **合并 `main` 无冲突预判**：
   - 对比 `6624d0e..origin/main`（`3a9940b`）与 `6624d0e..2d3e8ea` 的改动文件集合：**重叠文件数为 `0`**，合并 `main` **无任何文件级冲突**。
4. **技术侧提请自报运行结果（供归档留痕，本机无 Docker/FastAPI 未复跑）**：
   - 技术侧提请声明已于提交前完成 Ruff 校验、契约 `--check` 零漂移、单元/切片/迁移测试 `90 passed`、SQLite 身份闭环与 ADR-001 回归 `79 passed, 2 skipped`、以及真实 MySQL 8.0 迁移往返与回归 `12 passed`。AST 静态清点上述 9 个核心测试文件 `test_*` 函数清单与断言目标一致，待合入 `main` 后在具备 Docker 的 CI / 集成环境中持续守护绿灯。

---

## 四、非阻塞后续提醒（不阻塞本次合并 `main`）

1. **小程序前端联调同步提醒**：[`src/mp-app/src/api/module_system/auth.ts`](../../src/mp-app/src/api/module_system/auth.ts#L113) 目前对 `/wx-phone-login` 的调用在后续 `mp-app` 正式联调阶段需同步传入 `login_code`（或改走 `wx-bind` + `wx-login` 闭环），否则将被后端按 `C4` 选项 A 返回 `422` 拒绝。
2. **`M5` 低风险优化（4 项）**：维持初审排期，留待 B2/B3 阶段顺手收口。
3. **PRD 第二段解锁衔接（方案 1 · 零返工）**：待技术团队将 `feat/t01-auth-d1-b1-b6` 合入 `main` 后，由第三方评审团队（或技术团队）将 `main` 定稿版 [`docs/07-contracts/prd-v3-ch6-evidence-contract.md`](../07-contracts/prd-v3-ch6-evidence-contract.md)（带 SSOT 指纹的只读镜像）同步至协同仓 `baseline/` 并刷新协同仓 `STATUS.md`，随后正式通知产品团队启动 PRD 第二段编写。
