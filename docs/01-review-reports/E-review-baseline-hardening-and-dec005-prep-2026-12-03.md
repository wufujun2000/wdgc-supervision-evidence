# 第三方专家专项评审单：一期底座安全加固、权限修正与 `DEC-005` 结构就绪

- **评审日期**：2026-12-03
- **审查对象**：工程代码仓 `wdgc-supervision-evidence`（`main` 基线 `6b7c60d`，含 `2a6fb39` 与 `076c4f7`）及三端代码（`src/backend/`、`src/platform-web/`、`src/mp-app/`）
- **协同基线对齐**：协同仓 `wdgc-supervision-evidence-collab`（`main` `51daf2f`）最新拍板决议 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)
- **定位说明**：本报告旨在协助技术团队**与产品侧 `r2` 修订/第二段起草双线并行**：
  - **阶段一（立刻并行，约 1~2 天）**：集中清理 FastapiAdmin 开源底座遗留安全口子（封窗加固）＋ 修复已发现的租户权限/冻结/节点库逻辑 Bug ＋ 对齐双端联调断点；
  - **阶段二（第二段开发前就绪）**：按项目负责人 2026-12-03 最新拍板 `DEC-005`，对 `evidence_contract/` 做减法瘦身（砍掉工地监控 90 天等过度设计，修正 8 处硬伤）并重生成新版 B6 第 6 章只读副本、补齐节点角色门槛 `min_duty_role` 与项目节点任务结构、前置预研小程序强制实拍限制。

---

## 阶段一：FastapiAdmin 开源底座封窗安全加固与现有 P0 修复（立即可启动）

> 以下多数安全洞源于开源框架自带旧路由与默认中间件尚未清理收口，不涉及推翻多租户核心架构，集中做一次“封窗大扫除”即可稳住底座。

### 1.1 开源底座高危安全口子封窗（`S-01` ~ `S-05`）

| 编号 | 问题摘要与代码证据 | 风险/后果 | 整改要求与验收标准 |
| :---: | :--- | :--- | :--- |
| **`S-01`** | **普通用户更新暴露明文密码字段、无超管防篡改保护、防暴破键按 `username` 记**：<br>1. [`UserUpdateSchema`](../../src/backend/app/modules/system/user/schema.py#L186-L192) 包含 `password` 字段；[`UserService.update`](../../src/backend/app/modules/system/user/service.py#L204-L233) 将请求参数直接落库，未哈希密码且未校验目标用户 `is_superuser`；<br>2. [`register_password_failure`](../../src/backend/app/modules/system/auth/service.py#L162-L181) 使用 `username` 作为 Redis 计数键前缀。 | `SYSADMIN` 借更新接口可修改/停用 `SUPERADMIN`、把明文密码直接写库；用户修改 `username` 后可绕过 5 错防暴破锁定。 | 1. 从 `UserUpdateSchema` 中彻底移除 `password` 字段，改密一律走独立安全口；<br>2. `UserService.update` 增加 `target.is_superuser` 保护，禁止 `SYSADMIN` 或他人停用/修改超管；<br>3. 账号级防暴破计数/锁改按不可变 `user_id` 建键（兼容登录前识别）；补单元测试覆盖。 |
| **`S-02`** | **通用重置密码接口绕过超管收口**：<br>[`reset_password_controller`](../../src/backend/app/modules/system/user/controller.py#L64-L74)（`PUT /system/user/password/reset/{id}`）仅验 `module_system:user:update`，允许拥有普通编辑权的 `SYSADMIN` 直接传入任意明文密码重置他人密码。 | 彻底架空 `T-04` 收口给 `SUPERADMIN` 的受控一次性 12 位随机密码重置防线。 | 一期停用或收口该开源旧接口：要么下线并统一收归平台受控随机重置入口，要么强收紧为仅 `SUPERADMIN` 可用且禁止外传明文密码（统一生成一次性随机强密 `no-store` 返回）。 |
| **`S-03`** | **公网匿名高危入口未关闭/未限流**：<br>1. [`register_controller`](../../src/backend/app/modules/system/user/controller.py#L87-L95)（`POST /system/user/register`）无鉴权公网开放自助注册；<br>2. [`start_oauth_login`](../../src/backend/app/modules/system/auth/oauth_service.py#L412-L446) 与 [`oauth` login 路由](../../src/backend/app/modules/system/auth/controller.py#L99-L108) 对传入的 `redirect_uri` 无域名白名单校验；<br>3. [`wx_qrcode_generate_controller`](../../src/backend/app/modules/system/auth/controller.py#L191-L215)（`POST /system/auth/wx-qrcode/generate`）无鉴权开放。 | 违背禁止公网自助注册红线；`redirect_uri` 存在任意网站 302 开放重定向（配置密钥后存在 Token 劫持与自动建号风险）；小程序码接口可被匿名无限刷耗微信配额。 | 1. 下线/关闭公网 `/register` 接口（或通过配置门禁默认永久关闭并返回 `403`/`404`）；<br>2. 一期不使用第三方 OAuth 登录，直接下线或默认禁用 `/oauth/*` 路由，若保留须强校验 `redirect_uri` 严格域名白名单并禁自动建号；<br>3. `/wx-qrcode/generate` 增加认证与限流保护。 |
| **`S-04`** | **操作日志明文落库 Refresh / Access JWT**：<br>[`_redact_sensitive` 与 `OperationLogRoute`](../../src/backend/app/core/router_class.py#L38-L103) 仅递归脱敏 `dict` 与 `list` 键值；对 `/token/refresh`、`/logout` 等传入顶层裸字符串的请求体直接原样 JSON 落库 `sys_log`。 | 全站用户 Refresh Token / Access Token 明文存入操作日志表，日志可查即等同会话泄露。 | 对敏感认证路由请求体或裸字符串体全量脱敏，同时确保请求头 `Authorization` 等敏感信息绝不进入 `sys_log`；新增回归测试验证刷新/登出后 `sys_log` 不含 JWT 片段。 |
| **`S-05`** | **Token 会话校验、登出与并发防暴破 4 处缺陷**：<br>1. `TOKEN_SLIDING_EXPIRE=True` 下，[`_authenticate`](../../src/backend/app/core/dependencies.py#L141-L202) 设 `verify_exp=False` 且未核验 Redis `ACCESS_TOKEN:{session_id}`（致 2h Access 有效期与轮换形同虚设，且滑动续期未重签 Refresh JWT）；<br>2. [`LoginService.logout`](../../src/backend/app/modules/system/auth/service.py#L735-L749) 不核对传入 token 的 `sub` 是否等于当前登录会话（IDOR 可踢他人下线），且 `decode_access_token` 默认 `verify_exp=True` 导致在线满 2h 后无法登出；<br>3. WebSocket 鉴权调用 [`_authenticate`](../../src/backend/app/core/dependencies.py#L106-L108) 未传 `request_path`，直接绕过 [`pwd_must_change` 拦截](../../src/backend/app/core/dependencies.py#L238)；<br>4. [`UserService.change_password`](../../src/backend/app/modules/system/user/service.py#L373-L397) 旧密码核验无防暴破，[`register_password_failure`](../../src/backend/app/modules/system/auth/service.py#L162-L180) 非原子 `GET/SET` 并发可绕过 5 错锁；[`resolve_token_client`](../../src/backend/app/modules/system/auth/service.py#L210-L215) 轻信客户端 `login_type` 可把 PC 7 天会话刷成 30 天。 | 令牌吊销不彻底、可用他人 Refresh/Access Token 互相踢出、首登未改密账号可直连 WS、并发暴破可绕过阈值、客户端传 `mp` 可绕过 PC 7 天上限。 | 1. 在 `_authenticate` 中校验 `ACCESS_TOKEN:{session_id}` 存在性及与传入 token 一致性，明确滑动过期与 Refresh JWT 重签策略；<br>2. `/logout` 校对传入 token 归属或仅清退当前会话且兼容已过期 Access Token 正常退出；<br>3. WebSocket 同步拦截 `pwd_must_change == True`；<br>4. `change_password` 接入账号级 5 错防暴破，计数改为 Redis 原子 `INCR`/`EXPIRE`（Lua 或管道）；<br>5. 端型识别（`pc`/`mp`）收紧为与端入口路由或服务端签发通道强绑定（微信小程序专用登录端点签 `mp`，PC 端登录入口禁客户端篡改刷成 `mp`）。 |

### 1.2 租户隔离、权限与节点库逻辑 Bug 修复（`B-01` ~ `B-05`）

| 编号 | 问题摘要与代码证据 | 风险/后果 | 整改要求与验收标准 |
| :---: | :--- | :--- | :--- |
| **`B-01`** | **租户列表权限“该拦的没拦、该放的被锁死”**：<br>1. [`TenantMemberService.list_members`](../../src/backend/app/modules/tenant/member/service.py#L122-L124) 与 [`TenantProjectService.list_projects`](../../src/backend/app/modules/tenant/project/service.py#L63-L65) 无角色权限与项目范围过滤；<br>2. [`TenantProjectService.list_project_members`](../../src/backend/app/modules/tenant/project/service.py#L288-L292) 强行调用 `require_project_role`。 | 监理员 `SA` 可拉出全企业成员名单与所有项目；反之，未在项目任职的企业拥有者/获授权管理员打开 `P-TEN-05` 任命页被 403 挡住，连当前任命名单都看不到。 | 1. `list_members` 限 `TENANT_OWNER` 及具备 `tenant_member_manage` / `tenant_admin_manage` / `project_member_assign` 等授权管理员可读（或按业务范围受控脱敏字段返回）；<br>2. `list_projects`：拥有者/获`项目建档管理`或`项目成员任命`权限管理员看本企全量项目，普通 `SZ`/`SP`/`SA` **仅返回本人当前有在任任命的项目**；<br>3. `list_project_members` 同时放行拥有者与获`项目成员任命`管理员（解除 `P-TEN-05` 死锁）。 |
| **`B-02`** | **企业冻结清退误踢已离职老员工 ＋ commit 前清 Redis**：<br>[`EnterpriseService._purge_tenant_sessions`](../../src/backend/app/modules/platform/enterprise/service.py#L165-L201) 查询 `tenant_id` 全部成员绑定未过滤 `status == 0`，且在 `await self.db.commit()` 之前执行 Redis 清会话。 | 曾在 A 企业离职（`status=1`）、现已在 B 企业正常工作的人，A 冻结时会把他当前在 B 企业的活跃登录踢下线；若后续事务异常回滚，会话也已被不可逆清光。 | `_purge_tenant_sessions` 只查 `status == 0` 且 `is_deleted == False` 的在任成员；冻结与所有权移交的全部 Redis 踢会话操作一律移至 `await self.db.commit()` 成功之后。 |
| **`B-03`** | **低权管理员可撤销高权管理员**：<br>[`TenantMemberService.revoke_admin`](../../src/backend/app/modules/tenant/member/service.py#L300-L322) 仅校验操作者具备 `tenant_admin_manage`，未校验目标管理员权限集是否为操作者自身权限子集。 | 只被授予“管人”权限的低权管理员，可以把拥有 5 项全权限的高级管理员一刀撤销。 | `revoke_admin` 增加与 `_grant_admin` 同等的越权子集校验：非 `TENANT_OWNER` 操作者无权撤销拥有自己未持有权限的管理员（违者返 `403 EX-02`）。 |
| **`B-04`** | **平台账号混入、租户上下文残留与软删占号**：<br>1. [`MemberService.bind`](../../src/backend/app/modules/platform/member/service.py#L640) 等多处绑定入口只校验 `is_superuser`，未拦截 `SYSADMIN`；且平台域接口未强制隔离清除 `TenantRequestContext`，ORM 租户钩子易在平台操作时跨租户误过滤；<br>2. `sys_user` 软删未释放 `mobile`/`username` 唯一约束；`biz_tenant_member.user_id` 设级联删除存在误删历史链风险。 | 平台运维账号若误绑进租户会造成跨租户误滤或 500；员工账号软删后该手机号永久无法再建号。 | 1. 平台与租户全量绑定/开通/补设/复职入口一律禁止平台角色（含 `SUPERADMIN` 与 `SYSADMIN`）绑入企业，平台域路由入口或服务层显式清空 `TenantRequestContext`；<br>2. `sys_user` 软删按规范释放唯一占坑（如后缀时间戳归档）并同步清退会话、任命及微信绑定；评估并将 `biz_tenant_member.user_id` 级联删除收紧为 `RESTRICT`。 |
| **`B-05`** | **标准节点库与锁版服务的并发及事务边界缺陷**：<br>1. [`BaselineService.import_nodes` / `publish_version`](../../src/backend/app/modules/platform/node_library/service.py#L136-L207) 未对版本行加行锁（并发导入可绕过草稿检查篡改已发布基线），且发布统计仅按 `is_deleted=False` 未过滤 `status=0`；<br>2. [`TenantNodeExtService.create_extension`](../../src/backend/app/modules/tenant/node_ext/service.py#L39-L78) 按 `is_deleted=False` 查重但唯一约束包含已软删行，软删后同码重建会 500；<br>3. [`ProjectBaselineLockService.lock`](../../src/backend/app/modules/tenant/node_ext/service.py#L153-L214) 在托管 session 内直接调 `rollback()`/`commit()` 破坏外层事务边界。 | 并发发版篡改基线、节点计数虚高、扩展节点删了重加 500、外层业务包事务被意外提交或回滚。 | `_require_draft` 对版本行加 `with_for_update()`；`publish_version` 统计仅计 `status == 0` 启用行；扩展节点查重与唯一键按软删策略对齐（拦截冲突返回 `409`）；`lock()` 与外层托管事务规范统一（仅由事务边界统一提交/用嵌套事务隔离冲突）。 |

### 1.3 现有双端前端联调断裂清单（`F-01` ~ `F-02`）

| 端型 | 断裂位置与现状问题 | 联调前必改内容 |
| :---: | :--- | :--- |
| **`src/platform-web`** | 1. [`enterprise.ts`](../../src/platform-web/src/api/module_platform/enterprise.ts#L67-L79) 中 `disableMember` 缺必填 `reason`、`transferOwner` 缺前端传 `password`、[`bindMember`](../../src/platform-web/src/api/module_platform/enterprise.ts#L150-L153) 缺必填 `reason`（联调必 422）；<br>2. 缺少补设解冻、正常补绑/复职、超管受控重置密码页面入口；<br>3. [`login/index.vue`](../../src/platform-web/src/views/module_system/auth/login/index.vue#L335-L359) 硬编码演示账号密码 `super/123456` 并露出注册/短信/OAuth 入口。 | 补齐 3 个接口参数与对应界面弹窗/字段；登录页清理硬编码默认密码与已禁用登录入口。 |
| **`src/mp-app`** | 1. [`alova.ts`](../../src/mp-app/src/http/adapters/alova.ts#L161-L167) 硬编码 `if (statusCode !== 200)` 直接拦死所有后端返回 `201 Created` 的创建接口，且未透传 `error_code`（导致前端无法识别 `WX_OPENID_UNBOUND` / `PWD_MUST_CHANGE`）；[`L117`](../../src/mp-app/src/http/adapters/alova.ts#L117) 键名误写为 `ContentType` 而非 `Content-Type`；<br>2. [`auth.ts`](../../src/mp-app/src/api/module_system/auth.ts#L112-L114) `wxPhoneLogin` 未传 `login_code`（已列 `r2` 附注），缺 `wx-bind` 接口；<br>3. [`login/index.vue`](../../src/mp-app/src/pages/login/index.vue#L57-L58) 密码框长度限制 `6~20` 字符直接拦死 `21~32` 位强密码；[`mine/index.vue`](../../src/mp-app/src/pages/mine/index.vue#L85-L116) 改密成功后未清除本地 Token 引导重登；个人资料更新传空字符串邮箱需改传 `null`。 | 放行 `2xx`（`200~299`）并透传 `error_code`、修正 `Content-Type`、补全 `login_code` 与 `wx-bind` 联调、密码校验放宽为 `8~32`（兼容老号可 `6~32`）、改密后强制清本地缓存跳转重登。 |

### 1.4 顺手并修的第一段 P1 遗留项清单
1. 补齐 `CurrentUserOutSchema.pwd_must_change` 与停用/冻结细化 `error_code`；
2. 补齐此前遗漏的 `plat_identity_audit` 写事件（企业冻结/解冻、租户新建成员、管理员设置/修改/撤销、项目创建/状态变更/普通任命与卸任）；
3. 收口 `batch_import`（禁止更新已有用户时静默把用户密码覆盖成默认密码 `PASSWORD_IMPORT_DEFAULT`）；
4. 修正 `export_list` 导出全量明文手机号（脱敏）及性别字典映射反转（[`user/service.py`](../../src/backend/app/modules/system/user/service.py#L663-L664) 对照 [`schema.py`](../../src/backend/app/modules/system/user/schema.py#L228) `0:男 1:女 2:未知` 存在错位）；
5. 将所有 `IntegrityError` 异常捕获里的全事务 `db.rollback()` 改为 `SAVEPOINT`（`begin_nested()`），避免误回滚外层前置审计或锁状态；修正登录失败响应避免枚举 `"用户不存在"` 与 HTTP 400 降级问题。

---

## 阶段二：对齐 `DEC-005` 的结构就绪、`evidence_contract` 瘦身重建与前置预研

> 本阶段服务于 PRD 第二段与后续 B2/B3 核心业务落地，建议技术团队先将下列接口/数据/契约改干净后再重新生成 B6 第 6 章只读副本，交由专家复核并放行产品原样嵌入 PRD。

### 2.1 `D-01`：身份与项目表结构对齐 `DEC-005`（接缝封口）
1. **`emp_no` 自动生成且防断链**：新增/开通/补设时 `emp_no` 改为**必填、服务端自动生成企业内唯一工号**；禁在职随意修改，停用成员工号永久锁定给本人历史（复职沿用、严禁分配他人）。
2. **`project_code` 自动生成 ＋ 独立 `project_record_no` ＋ 开竣工日期 ＋ 4 态守卫**：
   - `project_code`（即 `B001`）改为**系统自动生成全国通用唯一编号**（如 `PRJ-...`），建后只读锁定；
   - 新增独立可空字段 **`project_record_no`（项目备案号）**：非必填、不限定地区格式；
   - 补齐 `actual_start_date`（选填）与 `actual_completion_date`（项目流转到 `已竣工` 时强制必填）；
   - 项目状态流转接口强制校验 **`已竣工` 不可回退至其他状态**，明确 `已停工`/`已竣工` 的采集与任命写拦截。
3. **补齐第一段剩余闭环接口**：平台超管核验解绑微信 `openid` 接口（必填原因＋清会话＋审计）、平台全站停用/启用账号接口（**强校验禁直接全站停用任意有效企业当前唯一 `TENANT_OWNER`**）、以及按规范化 `mobile` 登录与绑定的后端支持。

### 2.2 `D-02`：节点库升级（`min_duty_role`）与项目节点任务结构设计
1. **节点角色门槛**：在 `plat_standard_node` 与 `biz_tenant_node_ext` 新增 `min_duty_role`（枚举 `SA`/`SP`/`SZ`，向下兼容：`SA` 门禁全项目三角色可拍、`SP` 禁 `SA`、`SZ` 仅 `SZ` 可拍）。继续坚持**结构先行、后台手标**，禁止代码从节点文案自动推导。
2. **项目节点任务表（`biz_project_node`）设计**：
   - 支持项目内 `SZ`/`SP`/`SA` 从锁定基线版本标准节点（及启用扩展）按施工实际部位多次选加生成项目节点任务；
   - 任务权限边界：`SZ` 全类（`01~11`）；`SP` 限本人被任命负责危大类；`SA` 全类可加/拍 `min_duty_role == 'SA'` 的节点（服务端在留证提交入口双重校验门槛）；
   - 任务三态极简字段：`pending（待留证）` / `closed_normal（已闭环正常）` / `pending_rectify（待整改复查）` → `closed_rectified（已闭环隐患已销项）`，取消一切多级线上审批流字段；
   - 增加**总监审阅批注**表/字段（记录审阅人、时间、意见，禁改原证据与完成态）。

### 2.3 `D-03`：`src/backend/evidence_contract/` 瘦身重构与 B6 重新生成（必须重生成 `RULE-03`）
针对此前从契约源码审计出的 8 项硬伤，按 `DEC-005` 统一一次性修正后，执行 `scripts/generate_prd_ch6_contract.py --check` 零漂移校验并提交专家复核：
1. **删除工地监控分支**：从 [`retention.py`](../../src/backend/evidence_contract/retention.py#L23) 删除 `MONITOR_RAW` / `monitor_raw` 本地 90 天代码分支，云端保留有效 4 档。
2. **放宽 `B001` 与 `B009` / `B010`**：
   - [`naming.py`](../../src/backend/evidence_contract/naming.py#L36) 与 [`schemas.py`](../../src/backend/evidence_contract/schemas.py#L54) 解除 `PROJECT_CODE_PATTERN`（`^TJ-\d{4}-\d{4}$`）地区锁定，匹配系统自动生成的全国通用 `project_code`；
   - [`naming.py`](../../src/backend/evidence_contract/naming.py#L40) `DOC_NO_PATTERN` 放开点号 `.`（兼容 `A.0.3`/`A.0.6` 等国标表号），并将 `paper` 介质定位调整为适配一期“小程序相机现场翻拍纸质单据照片”归档口径，避免无 `.pdf` 卡死或纸质扫描件错落 3 年销毁档；
   - 放宽 [`B010`](../../src/backend/evidence_contract/schemas.py#L63) 字数限制或增设短标题映射字段，解决 [`standard_nodes_215_v20261130.json`](../../docs/04-baseline-data/standard_nodes_215_v20261130.json) `215/215` 条 `risk_desc` 全超 20 字问题。
3. **解锁 `P` 类节点险情/隐患视频上传 ＋ 补齐标志位**：
   - 解除 [`schemas.py`](../../src/backend/evidence_contract/schemas.py#L153-L154) 与 [`naming.py`](../../src/backend/evidence_contract/naming.py#L152-L153) 对 `P` 类上传 `.MP4` 的绝对死锁（当标记隐患/险情/应急等场景允许录制上传视频）；
   - 在 24 字段或业务关联字段中补全 `_YJ`/`_JC`/`_LZ`/事故取证与留存引擎的字段映射，防止 [`resolve_retention`](../../src/backend/evidence_contract/retention.py#L102-L126) 判定悬空；明确普通 `P` 类 [`auto_delete_forbidden`](../../src/backend/evidence_contract/retention.py#L84-L87) 与到期经审批处置的语义一致性；修正 `00_非清单影像` 应急/督查防误降档规则。
4. **修复文件名冲突与边界崩溃**：
   - 文件名增加防重序号/毫秒段（防同一秒连拍两张在对象级 WORM 防覆写下撞名）；
   - 补全 [`MediaEvidenceMeta`](../../src/backend/evidence_contract/schemas.py#L159-L184) 对 `B304` 对象键各段与对应元数据字段一致性核验；
   - 修复 [`build_media_relpath` / `build_paper_relpath`](../../src/backend/evidence_contract/naming.py#L238-L261) 传入 `category_code="00"` 抛出 `KeyError` 崩溃；
   - 统一 [`B105`](../../src/backend/evidence_contract/schemas.py#L71) 文档枚举与代码校验（允许空/无）；修正 [`_check_ms_precision`](../../src/backend/evidence_contract/schemas.py#L39-L45) 真正校验 UTC 毫秒语义（不得因带毫秒/微秒规范倒挂错杀 `datetime.now(UTC)`）；
   - 第 6.6 节平台标准库维护角色补全 `SUPERADMIN` 与获授权 `SYSADMIN`。

### 2.4 `D-04` & `D-05`：小程序实拍前置预研与工程仓过期文档清理
1. **微信小程序相机实拍预研（`D-04`）**：依 `DEC-005` 小程序严禁从相册选图（`sourceType: ['camera']`）。请技术侧核实微信原生录像（常见 `maxDuration <= 60s` 上限）、压缩与弱网分片上传方案，提前将技术录影时长与文件大小上限同步给产品写进 PRD 第二段。
2. **过期文档清理（`D-05`，低优顺手清理）**：工程仓 [`README.md`](../../README.md)、[`docs/README.md`](../README.md) 与 [`system-architecture-design.md`](../03-architecture/system-architecture-design.md) 仍大面积以已作废的 **PRD v2.4、347 节点、12 类、`shadcn/ui`、已冻结的 `docs/06-collaboration/`** 作为现行指引，极易误导后续接入的研发或评审 Agent。建议技术负责人择机将其顶部标注历史版本或刷新入口导航。
