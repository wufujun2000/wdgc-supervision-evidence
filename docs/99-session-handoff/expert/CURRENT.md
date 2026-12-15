# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-15（工程仓 `main` 基于 `8b2f7f9` 完成 `T-0019` 分支 `fe8bc4c` 独立复核并放行合入 ／ 协同仓 `main` 水位 `e3c66f4`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`8b2f7f9`（及紧随本次 `T-0019` 复核报告与交接指针提交；**待技术团队合入 `origin/feat/b2-backend-precursor @ fe8bc4c`**）
  - **`T-0019`（`fe8bc4c`）独立复核通过（`Approve with Minor Comments`）**：技术侧已落地 7 项 `DELEGABLE_PERMISSIONS` 扩展与 `PLATFORM_OWNER_TRANSFER_PERMISSION` 对齐、租户审计查询 `GET /tenant/audit-logs`、`node_ext` 切换至 `tenant_node_ext_manage` 与 `T-06` 读权限收紧、`P1-02` 双向域隔离（`RoleService`＋3 平台路由全挂载）、`P2-01` `relock` 锁内 `changed` 去重审计、`E-01`/`E-02`/`E-05` 门禁与空白 `pending` 节点作废接口、`/system/auth/mp-password-login`（`channel="mp"`＋7 天 `S-05` TTL）、`project_node` 500 字上限与 `rectify_deadline` 东八区归一化、`biz_project` 9 字段档案单头迁移 `c5d6e7f8a9b0`（严守 `L-02`）及基线版本 `archive_version` 接口。专家隔离实跑 `alembic heads` 单头 `c5d6e7f8a9b0`、B6 `--check` 零漂移、Ruff 34 文件全绿、13 组核心回归 **`227 passed, 0 failed, 0 skipped`（229.35s）**（真实 MySQL 8.0 与真机 `code2session` 边界已标注）；登记 **3 P1**（`P1-01` B3 必挂 `require_mp_channel` 至 `/submit`·`/rectify-close`·上传接口并接 `biz_evidence_media` 拦作废；`P1-02` 负责人拍板 B2 按 `P-TEN-08` 放宽 `list_reviews` `SP` 所绑类别批注只读；`P1-03` `RoleService` 加 `cleared_tenant_context()` 与角色码大写归一）与 **3 P2**（含 `P2-01` 维持 `source == "tenant"` 审计边界），按 Zero-Drop 挂载至 **`T-0015` DoD**。已将看板 `T-0019` 转回 `技术团队` 合入 `main` 并刷新 `STATUS.md`。
- **协同仓 `main`**：`e3c66f4`（Tag `handoff/00-prd-v3.0-master-text-v1.0` 指向 `b15f9a2`）
  - **PRD 文本轨已彻底封板，双端原型分轨推进中**：专家 `r3-20261213-expert.md`（`7d37eb4` `Approve`）与技术打标（`9099669`）已收口 `T-0020`；PC 原型 B1 工程体检（`T-0023` · `r3-20261213-tech.md` `e3c66f4`）6 条避坑建议已同步产品 `T-0021`，当前 `T-0021`（PC B2~B3）与 `T-0022`（小程序 B4~B5）由产品团队推进中。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（含第 9 节双层表达规范；默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ 新版 [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)（文本冻结标签 `handoff/00-prd-v3.0-master-text-v1.0 @ b15f9a2`）
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓现行评审索引与最新复核报告**：[`docs/01-review-reports/README.md`](../../01-review-reports/README.md) ＋ [`E-review-t0019-b2-backend-precursor-2026-12-14.md`](../../01-review-reports/E-review-t0019-b2-backend-precursor-2026-12-14.md) ＋ [`E-review-t0009-tech-debt-and-relock-2026-12-09.md`](../../01-review-reports/E-review-t0009-tech-debt-and-relock-2026-12-09.md)
5. 双端原型评审入口：`reviews/00-prd-v3.0-master/`（待 `T-0021` PC 端与 `T-0022` 移动端分轨送审）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **分轨复核双端交互原型（`T-0021` PC B1~B3 / `T-0022` 移动 B4~B5）**：待产品按分轨交付铁律送审协同仓 `product/prototype/{pc,mobile}`，复核 Zero-Drop 交互收口（`M-01`/`L-01`/`L-02`）与技术 B1 体检建议（`T-B1-01`~`06`）后触发原型冻结 `handoff/` 标签。
2. **跟踪 `T-0015`（B2/B3 总攻预备卡）与 `T-0018`（OSS vs ROS WORM 选型）**：重点追踪 `T-0019` 挂载的 `P1-01`~`P1-03`、`P2-01`~`P2-03`（含 `P1-01` `require_mp_channel` 补挂 `/submit`·`/rectify-close` 及 `P1-02` `list_reviews` `SP` 放宽只读），以及对象存储两段 WORM 选型与 `T-0010` 微信真机 `code2session` / D-04 实拍 PoC。
3. **跟踪 `T-0019` 收口与 `STATUS.md` 同步**：确认技术团队将 `fe8bc4c` 合入工程仓 `main` 并把 6 项 P1/P2 并入 `T-0015` DoD 后关单。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：测试期允许 `v0.9-test-sa` 起步且 `409` 未标强门禁不松动；正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase` 并查收飞书看板 `当前接球角色 == 评审专家` 任务（严格遵守白名单校验后精确路径 `git add`，严禁 `git add .`）。
- 本机为 Intel Mac（`x86_64`），无运行中 Docker / MySQL / Redis 且默认无 `.venv` 与前端 `node_modules`；`uv.lock` 中 `cryptography==50.0.0` 无 `macosx_x86_64` 预编译 wheel 会触发 `rustup-init`，可在 `tmp/` 隔离构建 worktree 与 `tmp/.venv`（临时以预编译 `cryptography==48.0.1` 跑通其余锁版本，零改仓内文件，测完即清），外部环境限制须如实标注边界。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；坚持“抓大放小、实证精准、三层跨检”。
