# 提审前技术自审报告（TR-20261213-t0019-b2-backend-precursor）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支/提交 `feat/b2-backend-precursor @ 7149820`（对比基线 `main @ 8b2f7f9`，共 35 个变更文件、`+2166 / -113` 行）｜**协同仓基线水位**：`e3c66f4`（PRD v3.0 文本冻结标签 `handoff/00-prd-v3.0-master-text-v1.0 @ b15f9a2`）｜**关联看板任务**：`T-0019`

---

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review`（0 `TR-P0` / 0 `TR-P1` / 3 `TR-P2` 非阻塞衔接备注）
- **确定性门禁脚本（`python3 scripts/tech_self_check.py --base main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | `PASS` | `单头正常: c5d6e7f8a9b0 (head)` |
| B6 契约 `--check` | `PASS` | `生成物与 SSOT 一致: /home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | `PASS` | `All checks passed!（增量检查 34 个变更 Python 文件）` |
| `vendor/` 零改动 | `PASS` | `已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | `WARN` | `无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`（`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`；工作区另有白名单未跟踪 `src/platform-web/.env`，均未触碰或暂存） |

---

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。

- **阻断与中优问题**：**无（0 `TR-P0` / 0 `TR-P1`）**。

### [TR-P2-01] `RoleService._ensure_no_active_tenant_holder` 跨租户查表建议包裹 `cleared_tenant_context()`
- **位置与实证**：[`src/backend/app/modules/system/role/service.py#L184-L205`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/modules/system/role/service.py#L184-L205)
- **现状说明**：`_ensure_no_active_tenant_holder` 通过 ORM 查询 `select(BizTenantMemberModel.id)...` 校验目标角色是否被任意在职租户成员持有。`BizTenantMemberModel` 为 `TenantModelMixin` 模型，[`tenant_events.py#L26-L36`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/core/tenant_events.py#L26-L36) 会在 `TenantRequestContext` 非空时自动注入 `tenant_id == context.tenant_id` 过滤。当前正常 HTTP 请求走 `/system/role/*` 路径时 [`dependencies.py#L363`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/core/dependencies.py#L363) 不注入租户上下文，故当前路径无实质越权漏洞；但若未来从带租户上下文的内部任务或单测直接调用 `RoleService`，会仅检查单个租户而非全平台。
- **最小修复建议**：与 [`dependencies.py#L458`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/core/dependencies.py#L458)（`require_platform_domain_only`）保持一致，将 `_ensure_no_active_tenant_holder` 内的查询包裹在 `with cleared_tenant_context():` 中，形成跨调用上下文的纵深隔离。

### [TR-P2-02] B3 落地正式证据对象表时须接通两处 B2 先导挂点
- **位置与实证**：[`src/backend/app/core/dependencies.py#L385-L396`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/core/dependencies.py#L385-L396)（`require_mp_channel`）、[`src/backend/app/modules/tenant/project_node/service.py#L589-L602`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/modules/tenant/project_node/service.py#L589-L602)（`_has_linked_evidence`）
- **现状说明**：本次 `T-0019` 为纯后端 B2 先导单，尚无 `biz_evidence_media` 表与现场上传接口。`require_mp_channel`（拒绝 `channel != "mp"` 返回 `403 EX-11`）已在单测中直测验证，`void_project_node` 已校验 `node_status == "pending"`、`submitted_at`/`submitted_by_user_id` 及 `BizProjectNodeReviewModel` 存在性并留有 B3 挂载注释。
- **最小修复建议**：B3 落地证据上传接口时：① 全部现场实拍上传/分片接口强制挂载 `Depends(require_mp_channel)`；② `_has_linked_evidence` 同步补齐 `biz_evidence_media`（含未固化草稿与已固化对象）关联记录拦截。

### [TR-P2-03] 项目备注历史字段长度校验与差异对比文案微对齐
- **位置与实证**：[`src/backend/app/modules/tenant/project/schema.py#L60`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/modules/tenant/project/schema.py#L60) / [`#L118`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/modules/tenant/project/schema.py#L118)（`description`）、[`src/backend/app/modules/tenant/node_ext/service.py#L442-L445`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/modules/tenant/node_ext/service.py#L442-L445)（`diff_target_version`）
- **现状说明**：① PRD v3.0 `§5.3.1` 写明「项目备注 ≤300 字符」，既有 `ProjectCreateSchema.description` / `ProjectUpdateSchema.description` 暂未加 `max_length=300`；② `diff_target_version` 中 `if target_ver.status != 1` 已正确拦截已归档版本（`status == 2`），仅错误提示仍写“未发布”（`create_extension` 与 `lock_with_status` 已更新为“未发布或已归档”）。
- **最小修复建议**：后续顺手补齐 `description` `max_length=300`（如无历史超长存量兼容顾虑）并将 `diff_target_version` 提示同步为“未发布或已归档”。

---

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | ① `DELEGABLE_PERMISSIONS` 完整扩展至 7 项（`tenant_audit_view`、`tenant_node_ext_manage`、`tenant_evidence_export`），`PLATFORM_OWNER_TRANSFER_PERMISSION` 对齐为 `"module_platform:enterprise:transfer"`（[`tenant_permission.py`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/core/tenant_permission.py#L34-L48)）；<br>② 专家 `T-0009` 遗留 `P1-01` 落地：`relock_project` 切至 `tenant_node_ext_manage`，扩展节点 REST 3 端点及 `list_project_nodes` / `list_reviews` / `_require_read_access` / `get_project` / `list_projects` 收紧对齐 `T-06`（收回仅持 `project_member_assign` 且未获任命者的基线/节点/批注查看权）；<br>③ 业务门禁与 `T-0017-B2-01`~`05` 对齐：`E-01` 禁跨人 `SA` 销项（`403 NODE_DUTY_ROLE_FORBIDDEN`）、`E-02` `PREPARING(2)` 提示禁提交（`409 PROJECT_WRITE_FORBIDDEN_IN_STATUS`）、`E-05` `SA` 仅看全部 `pending` 与本人已提交节点/批注、`M-01` 3 处 `max_length` 收紧至 `500`、`L-01` `rectify_deadline` 纯日期归一化至东八区 `23:59:59+08:00`（UTC 存储）且超期不阻断销项；<br>④ 新增 `POST /platform/node-library/versions/{id}/archive`（`status=2`）及 `POST /tenant/projects/{id}/nodes/{nid}/void`（零证据 `pending` 节点作废）；B6 契约 `--check` 零漂移，`vendor/` 零改动。 |
| 2. 模型、迁移与并发 | 通过 | ① 新迁移 [`2026_12_13_2350_c5d6e7f8a9b0.py`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/alembic/versions/2026_12_13_2350_c5d6e7f8a9b0.py) 保持单头链（`b4c5d6e7f8a9 -> c5d6e7f8a9b0 (head)`），为 `biz_project` 补齐 9 个可空基础档案列（严守 `L-02` 不包含分包单位与总监注册号），`upgrade`/`downgrade` 对称且与 `BizProjectModel`、`environment-isolation-and-production-initialization.md` 一致；<br>② `P2-01` 并发幂等去重审计落地：`ProjectBaselineLockService.lock_with_status` 在项目行锁内返回 `(out, previous_version_id, changed)`，仅真实切换时写入 `project_baseline_relock` 审计；<br>③ `archive_version` 在非 SQLite 方言下加 `FOR UPDATE` 行锁，状态 `0 -> 2` 与重复归档均返回 `409`；`void_project_node` 采用 `WHERE node_status='pending' AND submitted_by_user_id IS NULL AND submitted_at IS NULL AND lock_version=expected_version` 条件更新与 `rowcount != 1` 冲突拦截。 |
| 3. 权限域隔离与安全 | 通过 | ① 专家 `T-0009` 遗留 `P1-02` 双向域隔离落地：`require_platform_domain_only` 提升至 [`core/dependencies.py#L443-L474`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/core/dependencies.py#L443-L474) 并统一挂载到 `EnterpriseRouter`、`PlatformUserAdminRouter`、`NodeLibraryRouter`；`RoleService` 禁止对在任租户成员持有的角色追加 `module_platform:*` 菜单或改为平台高权角色码（`403 PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN`）；<br>② `T-01` 落地 `/system/auth/mp-password-login`：走 IP 限流、`code2session` 强校验小程序环境、账号密码校验与 5 错锁 15 分钟、防枚举时序、`OperationLogRoute` 脱敏密码/`code`/令牌，签发 `channel="mp"` 并强锁 `forced_token_client="pc"`（7 天 `S-05` TTL），`/token/refresh` 轮换保留 `channel`；<br>③ `GET /tenant/audit-logs` 与 `GET /tenant/owner-audit` 统一受 `tenant_audit_view` 保护，`list_tenant_audit` 严格限定 `tenant_id == 当前租户` 且 `source == "tenant"`；无新增凭证/敏感文件入库。 |
| 4. 双轨前端与原型边界 | 不涉及 | 本分支 `main...HEAD` 全部 35 个变更文件均为文档、迁移与 `src/backend/` 代码及测试，零触碰 `src/platform-web/`、`src/mp-app/`、`src/tenant-web/` 或协同仓。 |
| 5. 测试实证与洁净度 | 通过 | ① 新增 [`test_t0019_b2_backend_precursor.py`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/tests/test_t0019_b2_backend_precursor.py)（8 个端到端/模型用例）并同步更新 `test_e_review_2026_11_25.py`、`test_tenant_adr001.py`、`test_node_library_mysql.py`（含 `P2-01` 真实 MySQL 并发测试）；<br>② 增量 34 个 Python 文件 Ruff `--no-fix` 全绿；`test_error_code_single_source.py` 与 `test_security_defaults.py` 静态 AST/安全默认值护栏全绿；工作区仅存 4 个既有未跟踪本地 `.env*` 文件，未触碰未暂存。 |

---

## 4. 本次实跑验证与未覆盖声明

- **本次干净会话亲自实跑命令与结果**（全部只读执行、退出码 `0`）：
  1. `python3 scripts/tech_self_check.py --base main` → **退出码 `0`**（Alembic 单头 `c5d6e7f8a9b0 (head)`、B6 契约零漂移、34 个变更 Python 文件 Ruff `--no-fix` 全绿、`vendor/` 2 个嵌套仓洁净、仅 3 项既有未跟踪 `.env*` WARN）；
  2. `cd src/backend && .venv/bin/alembic history -r b4c5d6e7f8a9:head` → **退出码 `0`**（确认单链 `b4c5d6e7f8a9 -> c5d6e7f8a9b0 (head)`）；
  3. `cd src/backend && .venv/bin/pytest -q tests/test_t0019_b2_backend_precursor.py tests/test_e_review_2026_11_25.py tests/test_tenant_adr001.py tests/test_t0009_tech_debt_and_relock.py tests/test_migrations.py tests/test_node_library_api.py tests/test_error_code_single_source.py tests/test_security_defaults.py` → **退出码 `0`**，实测结果 **`120 passed, 16 warnings in 244.36s (0:04:04)`**（0 failed, 0 skipped；SQLite + Mock Redis，其中 `mp-password-login` 通过 `monkeypatch` 替换 `wx_mini_service.code2session`）。

- **本次未在干净会话重跑 / 未覆盖范围**：
  1. **SQLite 全量回归套件**：主会话报告 `881 passed, 15 skipped, 65 warnings in 455.69s`，本干净隔离会话重跑了上述 8 组与 `T-0019` 直接相关的核心回归（120 用例），未重跑其余历史全量用例；
  2. **真实 MySQL 8.0 迁移与并发验证**：主会话报告在 `127.0.0.1:3307/wdgc_supervision_test` 完成 `alembic upgrade head`（`c5d6e7f8a9b0`）、`downgrade b4c5d6e7f8a9`、`upgrade head`、`compare_metadata`（`[]`）及 `TEST_MYSQL_URL` 下 MySQL 用例 `13 passed in 19.08s`；本只读自审会话严格遵守不写库红线未重跑 MySQL DDL/迁移命令，对 [`test_node_library_mysql.py`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/tests/test_node_library_mysql.py#L273-L390) 新增 `test_mysql_p201_concurrent_idempotent_relock_single_audit` 与迁移 [`2026_12_13_2350_c5d6e7f8a9b0.py`](file:///home/wufujun/Project/wdgc-supervision-evidence-stack/wdgc-supervision-evidence/src/backend/app/alembic/versions/2026_12_13_2350_c5d6e7f8a9b0.py) 采用源码与 SQLite 探针直审；
  3. **真实微信服务端 `code2session` 与物理真机联调**：`mp-password-login` 在真实微信小程序环境与微信服务器交互未实测（待 `T-0010` 真机条件就绪后联合实测）；
  4. **双端前端工程**：本分支零前端改动，未执行前端测试或构建。
