# `T-0019` B2 先导纯后端分支（`fe8bc4c`）独立复核放行报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0019`**（`P1-本周必做`） |
| 复核对象 | 工程仓分支 **`origin/feat/b2-backend-precursor`**（功能实现提交 **`7149820`**，提审自审补证提交 **`fe8bc4c`**，基于 `main @ 8b2f7f9`；合计变更 **`36` 个文件、`+2238 / -113` 行**；严格遵守双角色视角隔离红线跳过读取 `docs/99-session-handoff/tech/`，对其余变更逐行审查） |
| 复核依据 | ① 协同仓文本冻结基线 [`00-prd-v3.0-master.md`](../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)（Tag `handoff/00-prd-v3.0-master-text-v1.0 @ b15f9a2`，协同仓 HEAD `e3c66f4`）、[`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)、[`RULE-01 v1.2`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md)；<br>② 协同仓联审结论 [`r1-20261208-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r1-20261208-expert.md)、[`r2-20261210-tech.md`](../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r2-20261210-tech.md)（`T-0017-B2-01`~`05`）、[`r2-20261210-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r2-20261210-expert.md)（`M-01`、`L-01`、`L-02`）；<br>③ 工程仓前序复核 [`E-review-t0009-tech-debt-and-relock-2026-12-09.md`](./E-review-t0009-tech-debt-and-relock-2026-12-09.md)（`2687af4` 登记之 `P1-01`、`P1-02`、`P2-01`）；<br>④ 飞书跨团队任务看板 `T-0019` 完成标准（DoD）及 **2026-12-15 项目负责人拍板确认口径**。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、测试代码或协同仓文件；在被 `.gitignore` 忽略的 `tmp/wt-t0019`（detached HEAD `@ fe8bc4c`）与 `tmp/.venv`（Python `3.12.11`）隔离环境中完成，验证完毕后已彻底移除 worktree 与 `tmp/.venv`：<br>1. 逐文件审阅 `8b2f7f9..fe8bc4c` 全部 36 个变更文件（含迁移、Schema、Service、Controller、测试与自审报告）；<br>2. 本地实跑 `alembic heads`（单头 `c5d6e7f8a9b0`）与 `alembic history`、`scripts/generate_prd_ch6_contract.py --check`、Ruff `--no-fix`（34 个变更 Python 文件）、`scripts/tech_self_check.py --base main`，以及 **13 组核心后端/迁移/契约回归套件（`227 passed, 24 warnings in 229.35s`，0 failed / 0 skipped，SQLite + Mock Redis，含 `c5d6e7f8a9b0` 升降级往返探针与 `mp-password-login` mock `code2session`）**；<br>3. 如实标注环境与边界：本机为 Intel Mac（`x86_64`），因 `uv.lock` 中 `cryptography==50.0.0` 无 `macosx_x86_64` 预编译 wheel 触发 `rustup-init`，故在**零修改仓库文件**前提下在 `tmp/.venv` 临时使用预编译 `cryptography==48.0.1`（其余包严格按 `uv.lock` 冻结版本）；本机无运行中 Docker / MySQL 8.0（`127.0.0.1:3307` down）/ Redis（`6379` down），真实 MySQL 8.0 迁移往返、`compare_metadata`、`test_node_library_mysql.py` 与真实微信 `code2session` 均为源码直审，未在本机重跑。 |
| **裁定结论** | **`Approve with Minor Comments` —— 0 Blocker / 3 项中优衔接建议（P1）/ 3 项低优备注（P2）**<br>无阻塞项。经 **2026-12-15 项目负责人确认口径**，正式放行 `origin/feat/b2-backend-precursor @ fe8bc4c` 合入工程仓 `main`，并将全部 3 P1 + 3 P2 按 Zero-Drop 关单门禁待合入后并入未关闭预备卡 **`T-0015` DoD** 承接。 |

---

## 一、双层总评（先通俗、后契约）

- **【通俗说明（给人看）】**：本次技术团队提前交付的这批纯后端能力整体完成度很高，没有任何阻塞主分支合入的硬伤：企业管理员新增的 3 项权限和审计日志隔离都已按新需求落位；平台账号和企业账号进一步互相锁死隔离，不会互相串门；隐患只能由原排查人、对应专业监理或总监销项，刚添加还没传过照片的空白任务可以撤回作废；老板兼总监在微信小程序用账号密码登录的专用通道也已打通；项目建档新增的 9 个基础字段和平台标准库版本归档都没有偏离既定边界。需要提醒并入下一阶段联调清单的是：电脑端防直传现场证据的通道校验目前只写成了工具函数、还没挂到具体的提交流程接口上，专监查看列表和查看总监批注的可见范围还有一处小口径没拉齐，这两项加上技术自审自留的 1 条跨租户上下文防护建议一起提级为必对齐中优项。
- **【精准口径与锚点（给 Agent/开发看）】**：分支 `origin/feat/b2-backend-precursor @ fe8bc4c` 完整落实 `T-0019` DoD 所列 8 项纯后端交付，与 `PRD v3.0` 文本冻结基线（`handoff/00-prd-v3.0-master-text-v1.0 @ b15f9a2`）、`DEC-005` 及 `T-0009` 衔接项保持一致。专家复核同时对技术自审 `docs/05-verification/internal-reviews/TR-20261213-t0019-b2-backend-precursor.md` 所列 `TR-P2-01`~`03` 独立重估，将 `TR-P2-02`（补充 `/submit`、`/rectify-close` 漏挂）与 `TR-P2-01` 提级为 `P1-01`、`P1-03`，新增检出 `list_project_nodes` 与 `list_reviews` 的 `SP` 视角不一致（`P1-02`）及审计分页/并发细节（`P2-01`、`P2-02`），并写入 **2026-12-15 项目负责人明确补充的两项定案口径**（`P1-02` `SP` 按所绑危大类别放宽批注只读；`P2-01` 维持 `source == "tenant"` 审计边界）。

---

## 二、T-0019 八大核心交付维度核验结论（全部 PASS）

| 维度 | 对应 DoD / 基线 | 复核结论 | 核验代码与实证证据（分支 `origin/feat/b2-backend-precursor @ fe8bc4c`） |
| :--- | :--- | :---: | :--- |
| **1. 权限码扩展、审计日志与 `T-06` 收紧** | DoD #1 / `P1-01` / `T-0017-B2-03` | **PASS** | • `src/backend/app/core/tenant_permission.py:34-48`：`DELEGABLE_PERMISSIONS` 扩展为完整 7 项（补入 `tenant_audit_view`、`tenant_node_ext_manage`、`tenant_evidence_export`）；`PLATFORM_OWNER_TRANSFER_PERMISSION` 对齐为 `"module_platform:enterprise:transfer"`（全仓检索 `"platform:owner:transfer"` 0 残留；`platform/enterprise/service.py:50`、`platform/member/service.py:650,656` 已切换常量引用）。<br>• `tenant/node_ext/service.py:543` 及控制器 3 个扩展节点接口（`node_ext/controller.py:88-125`、`service.py:586-657`）写操作统一切换至 `tenant_node_ext_manage`。<br>• `T-06` 读权限收紧：`node_ext/service.py:350-352`（`_require_read_access`）、`project_node/service.py:296,632` 与 `project/service.py:136,240` 收回仅持 `project_member_assign` 且未获任命管理员对基线/节点/批注的读权，同时保留 `list_projects` 与 `list_project_members` 只读防止任命死锁。<br>• `tenant/member/controller.py:129-137` 与 `service.py:456-475` 落地 `GET /tenant/audit-logs`（受 `tenant_audit_view` 保护，强制 `tenant_id` 租户隔离）及 `owner-audit` 权限对齐。 |
| **2. 双向域隔离纵深补齐** | DoD #1 / `P1-02` | **PASS** | • `core/dependencies.py:443-474` 将 `require_platform_domain_only` 提升至公共认证依赖，拦截 `tenant_id is not None` 或在职租户成员（`status=0` 且 `is_deleted=False`）请求（`403 PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN`）。<br>• `EnterpriseRouter`（`platform/enterprise/controller.py:33`）、`PlatformUserAdminRouter`（`platform/user_admin/controller.py:29`）与 `NodeLibraryRouter`（`platform/node_library/controller.py:31`）均已在路由器级统一挂载 `Depends(require_platform_domain_only)`。<br>• `system/role/service.py:133-134,184-218` 拦截给已被在任租户成员持有的角色追加 `module_platform:*` 菜单或将角色码改为平台高权码。 |
| **3. `relock` 并发去重审计** | DoD #2 / `P2-01` | **PASS** | • `tenant/node_ext/service.py:225-301,548-573` 新增 `lock_with_status()` 在项目行锁内返回 `(out, previous_version_id, changed)`；`relock_project` 仅在 `changed=True` 时写 `project_baseline_relock` 审计，消除未传 `expected_lock_version` 并发幂等同目标换锁的重复审计日志；`lock()` 签名对既有调用方完全兼容。<br>• `test_node_library_mysql.py:273-390` 新增 `test_mysql_p201_concurrent_idempotent_relock_single_audit`（真实 MySQL 并发去重用例）。 |
| **4. `E-01`/`E-02`/`E-05` 与空白任务作废** | DoD #2 & #3 | **PASS** | • `E-01` 隐患销项：`project_node/service.py:420-434` 先经 `_get_actor_appointment` ＋ `_enforce_duty_gate` 校验当前在任成员门槛与危大类别，再于 `L428` 拦截跨人 `SA` 销项（`403 NODE_DUTY_ROLE_FORBIDDEN`），放行原留证人（仍符合门槛类别）/对应类别 `SP`（`SA`/`SP` 门槛）/本项目 `SZ`。<br>• `E-02` 筹备中(2)门禁：`L321-331,405-415` 在 `submit` 与 `rectify_close` 严格仅放行 `IN_SUPERVISION(0)`，对 `PREPARING(2)` 返回明确提示与 `409 PROJECT_WRITE_FORBIDDEN_IN_STATUS`。<br>• `E-05` `SA` 可见范围：`L302-309` 列表限 `min_duty_role == 'SA'` 且 `(pending 或 本人提交)`；`L640-649` 批注查看同步限制。<br>• 空白 `pending` 节点作废：`project_node/controller.py:58-71`、`schema.py:132-146`、`service.py:529-624` 落地 `POST /tenant/projects/{project_id}/nodes/{node_id}/void`，限制 `PREPARING(2)`/`IN_SUPERVISION(0)`、原选加人（`created_id`）或本项目 `SZ`、零提交/零批注、条件 `UPDATE`（含 `submitted_by_user_id IS NULL`、`submitted_at IS NULL` 与 `lock_version == expected_version`），写 `project_node_void` 审计。 |
| **5. 小程序专用账密登录 `mp-password-login`** | DoD #2 / `T-01` | **PASS** | • `system/auth/controller.py:206-222`、`schema.py:70-75`、`wx_mini_service.py:583-692` 落地 `POST /api/v1/system/auth/mp-password-login`（`config/setting.py:222` 入白名单，`core/router_class.py:57` 入 `_SENSITIVE_AUTH_PATHS` 脱敏密码/`code`/JWT）。<br>• 先调用 `code2session` 强制核验 `wx.login` `code`（fail-closed），再复用 `find_user_by_account`、哑哈希防枚举、5 错锁 15 分钟与 `USER_DISABLED` 拦截，签发 `forced_token_client="pc"`（沿用 `S-05` 7 天 TTL）＋ `channel="mp"`（`base_schema.py:98,113,224`、`auth/service.py:592-677`）；`refresh_token`（`auth/service.py:795-812`）与 `_authenticate`（`dependencies.py:375`）严格保留 `channel`；`dependencies.py:385-395` 定义 `require_mp_channel`。 |
| **6. 字数收紧与 `rectify_deadline` 归一化** | DoD #2 / `[T-0017-B2-01]` | **PASS** | • `project_node/schema.py:56,90,152` 将 `ProjectNodeSubmitSchema.submit_note`、`ProjectNodeRectifyCloseSchema.rectify_note` 与 `ProjectNodeReviewCreateSchema.content` 的 `max_length` 统一收紧至 `500`；`rectify_note` 独立存储不覆写 `submit_note`。<br>• `schema.py:59-84` 将纯日期 `YYYY-MM-DD` 与无时区时间统一归一化至东八区 `23:59:59+08:00` 并转 UTC 存储；超期不阻断销项。 |
| **7. `biz_project` 9 字段档案迁移** | DoD #3 / `[T-0017-B2-02]` | **PASS** | • 新迁移 `2026_12_13_2350_c5d6e7f8a9b0.py`（接续 `b4c5d6e7f8a9`）与 `project/model.py:28-46`、`schema.py:48-146`、`service.py:67-85,154-185` 补齐 9 个可空基础档案字段，严守 `L-02` 不包含“专业分包单位”与“注册监理工程师注册号”（走 `P-TEN-09` 导出弹窗补填/留白）；`update_project` 结合库内既有值跨字段校验 `planned_completion_date >= planned_start_date`；`downgrade()` 对称回滚；`environment-isolation-and-production-initialization.md:9` 同步更新单头指针。 |
| **8. 平台基线 `archive_version` 接口** | DoD #3 / `[T-0017-B2-05]` | **PASS** | • `platform/node_library/controller.py:87-99` 与 `service.py:242-276` 落地 `POST /versions/{version_id}/archive`（受 `require_platform_domain_only` 与 `module_platform:node_library:publish` 保护，非 SQLite `FOR UPDATE` 行锁下仅允许 `status 1 -> 2` 并写 `baseline_version_archive` 审计，草稿与重复归档返 409）。<br>• `project/service.py:98`（建项自动锁）、`node_ext/service.py:61,255,400,442`（扩展基准、`relock`、可用版本列表、差异比对）均严格限定 `status == 1`；同时 `assemble_project_nodes`（`L309-312`）与 `get_lock_summary` 放行存量已锁项目继续消费和溯源已归档版本。 |

---

## 三、非阻塞衔接建议（0 Blocker / 3 P1 / 3 P2 — 全部并入 `T-0015` DoD）

### 3.1 中优衔接加固建议（P1，3 项）

1. **`P1-01`（原 `TR-P2-02` 独立提级＋补漏）：`EX-11` 渠道守卫 `require_mp_channel` 挂载补全与 B3 证据表联动**
   - **【通俗说明（给人看）】**：系统这次虽然做好了“拦截电脑端冒充手机传现场照”的检查工具，但目前只放在代码工具箱里做了单元测试，还没真正安装到现有的“提交节点履职证据”和“隐患整改销项”这两个业务入口上，导致拿着电脑端登录凭证依然能直接调接口把任务改成已完成或已销项；技术自审也只提醒了未来文件上传接口要挂检查，漏掉了这两个现有入口。下一阶段接入媒体上传表时，必须把所有现场实拍上传、非清单拍照、节点提交和整改销项入口全部挂上这个手机端渠道门禁，并同步堵住“有未固化照片草稿的空白任务不能被作废”的口子。
   - **【精准口径与锚点（给 Agent/开发看）】**：
     - 定位：`src/backend/app/core/dependencies.py:385-395`（`require_mp_channel`）、`src/backend/app/modules/tenant/project_node/controller.py:74-103`（`submit_project_node_controller`、`rectify_close_project_node_controller`）、`src/backend/app/modules/tenant/project_node/service.py:529-542`（`_has_linked_evidence`）。
     - 衔接要求（并入 `T-0015` DoD）：B3 落地 `biz_evidence_media` 表与媒体上传接口时，**强制在 `/projects/{project_id}/nodes/{node_id}/submit`、`/rectify-close`、全部现场实拍/分片上传接口及 `00_非清单影像` 提交接口统一挂载 `Depends(require_mp_channel)`**（拒绝非 `mp` 渠道返回 `403 EX-11`），改造对应测试改用 `mp` 渠道令牌；并在 `_has_linked_evidence` 中补入 `biz_evidence_media`（含草稿与已固化对象）关联存在性检查拦截空白作废。

2. **`P1-02`（专家新增检出＋负责人拍板定案）：专监（`SP`）查看节点列表与查看总监批注的门槛口径统一**
   - **【通俗说明（给人看）】**：如果一个工程里同一类危险作业下既有专监负责的节点，又有只允许总监亲自履职的高门槛节点，现在的设计会让专监在任务列表里看得见那条“仅限总监”的任务，但点开查看上面的总监批注时却突然报错“无权查看”。项目负责人已明确拍板按需求文档对齐为：专监对自己所负责危险类别下的节点，都可以只读查看上面的总监批注，但本身不能越权去拍照或销项。
   - **【精准口径与锚点（给 Agent/开发看）】**：
     - 定位：`src/backend/app/modules/tenant/project_node/service.py:298-301`（`list_project_nodes`）vs `L634-639`（`list_reviews`）。
     - **负责人 2026-12-15 拍板衔接要求（并入 `T-0015` DoD）**：B2 全栈联调前，按 PRD [`P-TEN-08`](../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md#L1201) 口径在 **`list_reviews` 中对 `SP` 放宽为按所绑危大类别（`node.category_code in actor_hazards`）只读查看批注**（不再因 `min_duty_role == 'SZ'` 拦截查看）；`create_project_node`、`submit_project_node` 与 `rectify_close_project_node` 的履职写权门槛（`_enforce_duty_gate`）保持严格不变。

3. **`P1-03`（原 `TR-P2-01` 独立提级）：`RoleService._ensure_no_active_tenant_holder` 显式清空租户上下文与角色码大小写规范化**
   - **【通俗说明（给人看）】**：后台检查“某个角色有没有被在职企业员工占用、防止被错加上平台管理菜单”的逻辑，目前直接按普通方式查成员表。如果未来这段逻辑被某个带有单家企业上下文的接口调用，系统底层的自动隔离钩子会把它悄悄限制成“只查当前这一家企业”，从而漏掉其他企业的在职成员。B2 阶段需在查询前先显式清空租户上下文，并统一大写比对平台高权角色编码。
   - **【精准口径与锚点（给 Agent/开发看）】**：
     - 定位：`src/backend/app/modules/system/role/service.py:133,184-205`（`_ensure_no_active_tenant_holder` 与 `update`）、`src/backend/app/modules/system/user/service.py:352`。
     - 衔接要求（并入 `T-0015` DoD）：B2 将 `_ensure_no_active_tenant_holder` 查询包裹在 `with cleared_tenant_context():` 中（与 `dependencies.py:458` 保持一致，避免 `tenant_events.py` 在租户上下文非空时注入单租户过滤），并将两处平台高权角色码集合比较统一为 `.strip().upper()` 后匹配。

### 3.2 低优优化备注（P2，3 项）

4. **`P2-01` 企业审计日志接口（`GET /tenant/audit-logs`）分页与多条件扩展（维持 `source == "tenant"` 边界）**
   - **【通俗说明】**：目前企业审计日志接口只支持按单个事件类型筛选，每次最多直接返回 200 条、不支持翻页；后续对接企业审计查询页时需补齐分页和筛选条件。按项目负责人拍板口径，企业审计查询继续维持只查企业自身业务操作记录，不向企业暴露平台侧的运维审计。
   - **【精准口径与锚点】**：`src/backend/app/modules/tenant/member/controller.py:129-137` 与 `service.py:460-475`；**负责人 2026-12-15 拍板口径**：B2 补齐 `P-TEN-AUD` 分页（`PageResultSchema`）、操作人/涉及项目/时间范围筛选时，**维持 `PlatIdentityAuditModel.source == "tenant"`（及 `tenant_id == 当前租户`）条件，不向租户暴露平台侧运维审计**。

5. **`P2-02` `void_project_node` 与 `add_review` 极低概率并发孤儿批注风险**
   - **【通俗说明】**：如果总监在某条空白任务刚要作废的同一毫秒并发追加一条批注，因追加批注不会改动任务本身的版本号，有可能出现任务被标成作废但下面还挂着一条有效批注的极端情况。后续接证据表时顺手给相关写入加同一把任务行锁或推进版本号即可杜绝。
   - **【精准口径与锚点】**：`src/backend/app/modules/tenant/project_node/service.py:484-511`（`add_review` 未锁 `biz_project_node` 行且未递增 `lock_version`）与 `L544-599`（`void_project_node`）；建议 B3 接 `biz_evidence_media` 时统一走节点行锁或推进 `lock_version`。

6. **`P2-03`（同 `TR-P2-03`）项目备注历史字段长度与基线差异错误文案微调**
   - **【通俗说明】**：项目表里旧的“项目描述/备注”输入框目前还没限制最多 300 字，另外对比已归档标准库版本时报错只提示“未发布”没提“已归档”，后续顺手补齐即可。
   - **【精准口径与锚点】**：`src/backend/app/modules/tenant/project/schema.py:60,118` 为 `description` 补齐 `max_length=300`（对齐 PRD `§5.3.1` L472）；`src/backend/app/modules/tenant/node_ext/service.py:444` 将 `diff_target_version` 报错文案“未发布”同步为“未发布或已归档”。

---

## 四、专家本地独立实跑实录 vs 外部环境未覆盖边界

| 验证项 | 验证主体与环境 | 实测结果与客观边界 |
| :--- | :--- | :--- |
| **Alembic 单头与迁移链路** | **专家本地实跑**（`tmp/wt-t0019` + `tmp/.venv`） | `alembic heads` 输出 **`c5d6e7f8a9b0 (head)`**；`alembic history -r a3b4c5d6e7f8:head` 确认单链 `f2a3b4c5d6e7 -> a3b4c5d6e7f8 -> b4c5d6e7f8a9 -> c5d6e7f8a9b0`。 |
| **B6 契约零漂移校验** | **专家本地实跑** | `tmp/.venv/bin/python scripts/generate_prd_ch6_contract.py --check` 退出码 **`0`**（`生成物与 SSOT 一致`）。 |
| **Ruff 只读静态检查** | **专家本地实跑**（`--no-fix --force-exclude`，`cwd=src/backend`） | 对 `8b2f7f9..fe8bc4c` 全部 34 个变更/新增 `.py` 文件执行，输出 **`All checks passed!`**。 |
| **技术确定性门禁脚本** | **专家本地实跑**（`scripts/tech_self_check.py --base main`） | `alembic_single_head`、`ruff_readonly_incremental`（34 文件）、`vendor_zero_touch`、`sensitive_forbidden_and_cleanliness` **4/5 直接 PASS**；仅因隔离 worktree 内无 `src/backend/.venv` 且 `tmp/.venv` 软链指向系统 Python 触发其子进程回落宿主 Python 报缺 `pydantic`，上述独立 `--check` 命令已确认 B6 通过。 |
| **核心后端/迁移/契约回归（13 组套件）** | **专家本地实跑**（`tmp/.venv`，Python `3.12.11`，SQLite + Mock Redis；因 Intel Mac `x86_64` 无 `cryptography==50.0.0` 预编译 wheel 临时使用预编译 `48.0.1`） | **`227 passed, 24 warnings in 229.35s (0:03:49)`（0 failed, 0 skipped）**：覆盖 `test_t0019_b2_backend_precursor.py`（含 `c5d6e7f8a9b0` SQLite `downgrade -> upgrade` 往返探针与 `mp-password-login` mock `code2session`）、`test_stage2_dec005_readiness.py`、`test_t0009_tech_debt_and_relock.py`、`test_e_review_2026_11_25.py`、`test_tenant_adr001.py`、`test_tenant_platform_api.py`、`test_tenant_isolation.py`、`test_node_library_api.py`、`test_migrations.py`、`test_error_code_single_source.py`、`test_security_defaults.py`、`test_evidence_contract.py`、`test_prd_contract_generator.py`。 |
| **真实 MySQL 8.0 / Redis、全量其余 SQLite 与真机** | **源码直审（未在专家本机重跑）** | 本机无运行中 Docker / MySQL 8.0（`127.0.0.1:3307` down）/ Redis（`6379` down），故真实 MySQL 8.0 迁移往返、`compare_metadata`、`test_node_library_mysql.py`（含 `P2-01` 并发用例）为源码直审；未重跑 13 组核心回归外的其余历史 SQLite 用例；`mp-password-login` 真实微信小程序 `wx.login` 与微信服务端交互待 `T-0010` 真机补测。 |

---

## 五、红线合规、合并安全性与转球指令

1. **红线零越权**：`8b2f7f9..fe8bc4c` 全部 36 个变更文件均在技术团队合法维护范围，`vendor/`、工程仓 `AGENTS.md`、`.rgignore`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/expert/` 改动数均为 **`0`**；临时环境清理后工程仓与协同仓工作区均洁净。
2. **合并 `main` 零冲突**：`git merge-base --is-ancestor main origin/feat/b2-backend-precursor` 校验通过（`FF_MERGE_OK`），可直接零冲突合入工程仓 `main`。
3. **Zero-Drop 转球与收口指令**：
   - 正式放行技术团队将 `origin/feat/b2-backend-precursor @ fe8bc4c` 合入工程仓 `main` 并推送远端；
   - 飞书看板 `T-0019` 已转回 **`技术团队`**（状态保持 `进行中`），请完成 `main` 合入与刷新协同仓 `STATUS.md` 后改 **`待确认关闭`** 转回 **`项目负责人`**；
   - **【关单门禁提示】含 6 项延后 P1/P2（`P1-01`~`P1-03`、`P2-01`~`P2-03`），请关单前完成三选一挂载（并入未关闭预备卡 `T-0015` DoD / 新建预备卡 / 显式放弃）**。
