# 技术团队会话交接指针（CURRENT）

> **维护归属**：仅限**技术开发团队 Agent** 覆写更新（专家侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/03-architecture/`、`docs/01-review-reports/`）。  
> **最后更新**：2026-12-09（对应工程仓 `main` 已完成 `T-0009` `ee75a5b` 与 `T-0012` `ADR-003`/首次只读盘点 ／ 协同仓 `main` `c5c9f2f`）

---

## 1. 当前双仓水位与主线状态

- **工程仓 `main`（已通过专家独立复核 [`E-review-t0009-tech-debt-and-relock-2026-12-09.md`](../01-review-reports/E-review-t0009-tech-debt-and-relock-2026-12-09.md) `2687af4` · `Approve with Minor Comments` 放行合并）**：
  1. **清零专家 `4ef4d93 §5` 全部 7 项随行建议**：`biz_project_node` 提交/销项条件乐观锁 `lock_version`（`rowcount != 1` 返 `409`）；`EnterpriseService.unfreeze` 校验 Owner 成员/账号有效态 ＋ `PlatformUserAdminService.change_user_status` 写后 `NOT EXISTS` 复核；`MediaEvidenceMeta` `B304` 精确校验 17 位本地毫秒及 `B105/attach_tag` 文件名标识；`biz_project_node` / `biz_project_node_review` 3 处外键收紧为 `RESTRICT` ＋ `hazard_code` 注释对齐 `(01~11)`（新单头迁移 `b4c5d6e7f8a9`）；`LoginService.refresh_token` 停用分支补 `401 USER_DISABLED` 与会话清退＋4 处补测；`platform-web` 解绑微信校验与 `mp-app` `chooseImage` 降级 `10MB` 拦截。
  2. **解除 `.mp4` 与大文件上传配置阻塞**：`setting.py` 放开 `.mp4`/`.pdf` 与 `50MB` 及 `EVIDENCE_*` 细粒度常量（同步补齐 `dual-environment-configuration-design.md` §6.6）；`upload_util.py` 补充 `video/mp4`、`ftyp` 魔数检测与 `.jpeg` 兼容。
  3. **`DEC-005 §五` 在监项目基线换锁（`relock`）与建项自动锁版**：新增 `node_ext/controller.py`（`GET /baseline-lock`、`GET /available-versions`、`GET /diff`、`POST /relock`），`relock` 严格仅作用于换锁后新选加节点、绝不改写存量节点快照；`TenantProjectService.create_project` 新建项目时若存在最新已发布基线则同事务自动锁定。
  4. **清零 `7d1261e`（`T-0008`）3 项 P1 + 2 组 P2**：`M-01` 双向域隔离（`UserService._set_user_roles` 拦截在职租户成员分配平台角色、`node_library/controller.py` 注入 `require_platform_domain_only` 保护全 7 端点并对齐 `successResponse` 201 静态护栏）；`M-02` `seed_test_baseline_v09.py` 显式锁定 `ENVIRONMENT`；`M-03` 生产空态去除测试脚本/库名暴露；`L-01` 架构文档单头号、`data_inventory.py` 注释及前端“已归档只读”标签；`L-02` 脚本软删同名拦截/实际角色分布及 `node_library` `ilike` 通配符转义。
- **核心基线锚点**：Alembic 单头 `b4c5d6e7f8a9`；新版 B6 契约 `2026-12-03-dec005-v2`（SSOT 指纹 `69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`，`--check` 零漂移）。
- **最新实跑验证实录（2026-12-09）**：
  - `T-0012` 治理补档与只读盘点：已落盘 [`ADR-003-fastapiadmin-baseline-selection.md`](../03-architecture/ADR-003-fastapiadmin-baseline-selection.md) 与 [`test-db-data-inventory-2026-12-09.md`](../05-verification/test-db-data-inventory-2026-12-09.md)；真实开发库 `wdgc_supervision_test` `data_inventory.py --env dev --format json` 只读盘点 `24` 张表零缺失（`system_seed` 237/237、`test_data` 136、`unclassified` 261 含 `v0.9-test-sa` 216 行、`business_baseline` 0），`test_data_inventory.py` 全绿；
  - 后端全量（SQLite + fakeredis）：`873 passed, 14 skipped`（0 failed）；
  - 真实 MySQL 8.0（`127.0.0.1:3307` `wdgc_supervision_test`）：`alembic upgrade head` → `b4c5d6e7f8a9 (head)`、`e1f2a3b4c5d6 ↔ b4c5d6e7f8a9` 三连迁移往返通过、`compare_metadata` 零差异（`[]`）、3 组 MySQL 套件 `12 passed in 20.37s`（0 failed, 0 skipped）；
  - `ruff check --no-fix`（本次全量改动文件）：`All checks passed!`；`generate_prd_ch6_contract.py --check` 退出码 `0`；
  - `platform-web`：`vitest` `7 passed (57 tests)`、`vue-tsc --noEmit` 与 `npm run build` 均退出码 `0`；`mp-app` `vue-tsc --noEmit` 退出码 `0`。
- **协同仓 `main`（`c5c9f2f`）**：PRD v3.0 阶段 A 专家（`T-0013` `b5a73ea`）与技术（`T-0014` `7f14cd5`）首轮评审已闭环，产品正按拍板口径在 `T-0001` 推进修订与阶段 B 原型。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`AGENTS.md`](../../AGENTS.md) 与协同仓 [`AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)
2. 最新最高业务裁决与新版第 6 章：协同仓 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)、[`RULE-03`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)
3. 工程仓现行评审与验证报告：[`E-review-t0009-tech-debt-and-relock-2026-12-09.md`](../01-review-reports/E-review-t0009-tech-debt-and-relock-2026-12-09.md)、[`E-review-g01-node-library-and-migrations-2026-12-07.md`](../01-review-reports/E-review-g01-node-library-and-migrations-2026-12-07.md)、[`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](../01-review-reports/E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)
4. B6 契约生成物：[`docs/07-contracts/prd-v3-ch6-evidence-contract.md`](../07-contracts/prd-v3-ch6-evidence-contract.md)
5. 全局看板与双环境配置规范：协同仓 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)、[`dual-environment-configuration-design.md`](../03-architecture/dual-environment-configuration-design.md)

## 3. 当前待推进技术事项（B2/B3 与看板待办）

1. **专家 `2687af4`（`T-0009`）随行非阻塞建议（2 P1 + 3 P2，B2/B3 顺手补齐）**：
   - `P1-01`：B2 落地 3 项新增租户可委托权限码时，将 `node_ext/service.py` `relock_project` 及租户扩展管理切换至 `tenant_node_ext_manage`，并在 `_require_read_access` 补入 `tenant_node_ext_manage` / `tenant_evidence_export`（同步收紧仅持 `project_member_assign` 且未获项目任命者的只读范围）；
   - `P1-02`：在 `RoleService._set_role_menus` 补齐“已有在任租户成员持有角色禁加 `module_platform:*` 菜单”反向域隔离，并将 `require_platform_domain_only` 提升至公共依赖复用到 `EnterpriseRouter`、`PlatformUserAdminRouter`；
   - `P2-01`~`P2-03`：`relock` 无 `expected_lock_version` 并发幂等去重复审计；B2/B3 专用证据上传服务强消费 `EVIDENCE_*` 限额与魔数硬拒；服务端统一生成 `B304` 后补齐反向附加标识一致性。
2. **`T-0010` 微信小程序真机联调与 D-04 实拍 PoC**：端到端验证 C4 `login_code`、多机型 30s/60s 录像体积与翻拍清晰度（需确认测试号 AppID 与物理真机条件）。
3. **B2/B3 对齐 `T-0013/T-0014` 拍板增量**：`mp-password-login` 专用渠道端点、`rectify_close_project_node` 非原留证人 `SA` 拦截、`list_project_nodes` `SA` 可见范围收紧、3 项新增租户可委托权限码与 `module_platform:enterprise:transfer` 对齐、`ProjectNodeReviewCreateSchema` 收紧至 500 字，以及阿里云 OSS / 雨云 ROS Object Lock（WORM）实测选型。

## 4. 本机 / 运行环境注意事项

- 未获当次明确授权禁止对真实库执行 `scripts/reset_test_data.py --execute`；本机工程仓存在 4 个未跟踪前端 `.env*` 文件勿触碰提交，环境边界见 [`docs/development-environment-setup.md`](../development-environment-setup.md)。本地 MySQL `wdgc_supervision_test` 当前已升至 `b4c5d6e7f8a9 (head)`。
- 严守目录隔离：`docs/06-collaboration/` 已冻结、`docs/99-session-handoff/expert/` 不读不改、协同仓 `reference-materials/` 默认不扫原件。
