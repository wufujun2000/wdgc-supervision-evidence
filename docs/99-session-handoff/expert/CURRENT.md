# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-18（完成 `T-0024` 独立复核并出具 `Request Changes`；协同仓 `STATUS.md` 刷新同步；工程仓 `main` 水位 `89dfedf` ＋ 本次报告）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`89dfedf`（含 `90a8518` `T-0019` 合入并关单 + `89dfedf` 雨云 ROS 对象锁实测 + 本次 `T-0024` 独立复核报告）
  - **`T-0024`（`origin/feat/t0018-double-layer-upload @ 37ad3f3`）独立复核裁定 `Request Changes`**：双层分片架构（客户端 2MiB → 私有聚合 `0700`/`0600` → 5MiB S3 Multipart + `VersionId` + `LegalHold=ON`）、15 分钟最终化租约、两段独立迁移（`d6e7f8a9b0c1` → `e7f8a9b0c1d2`）及真实 ROS 20/20 证据核心正确；专家隔离实跑 `tech_self_check` PASS、`alembic` 全链升降级往返 PASS、后端 `27 passed`、移动端 `vitest 19 passed` + `vue-tsc` + `eslint` PASS，但检出 **3 P0**（`B-01` `OperationLogRoute` 与 `PUT /chunks` 流式冲突及幂等绕过流控、`B-02` `complete()` 10s 超时与 409 状态机跨端契约断裂、`B-03` `Promise.withResolvers` 旧基础库崩溃风险）及 **2 项负责人要求本轮并修 P1**（`P1-01` `BizProjectModel.status == IN_SUPERVISION` 写门禁、`P1-03` JPEG 尾 64KB 窗口校验）。
  - **2026-12-18 负责人拍板同步**：`P1-02` 采用**选项 A（物理解耦）**——底层 S3 保持纯 ASCII 键（`evidence/{tenant_id}/{project_id}/{session_uuid}{ext}`），业务表存 `B304` 逻辑路径且导出按 `B304` 六段目录组织（后续入 `ADR-004` / `T-0015` 同步微调 `ADR-002` 与 `RULE-03`）；一期**放弃阿里云 OSS 对照，方向锁定雨云 ROS**（`T-0018` 仍保持 `进行中`）。
- **协同仓 `main`**：`a97d21f`（含 `handoff/00-prd-v3.0-master-text-v1.0 @ b15f9a2` 与 **`handoff/tenant-web-prototype-v1.0 @ 4d67265`**，PC 14 页双审放行并冻结交接；本次同步刷新 `STATUS.md`）

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ 新版 [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓最新复核报告**：[`docs/01-review-reports/README.md`](../../01-review-reports/README.md) ＋ [`E-review-t0018-double-layer-upload-2026-12-18.md`](../../01-review-reports/E-review-t0018-double-layer-upload-2026-12-18.md) ＋ [`E-review-t0019-b2-backend-precursor-2026-12-14.md`](../../01-review-reports/E-review-t0019-b2-backend-precursor-2026-12-14.md)
5. 移动端原型评审入口：`reviews/00-prd-v3.0-master/`（待 `T-0022` 移动端 B4~B5 送审）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **复验 `T-0024` 返修与跟踪 `T-0018` 定案**：待技术团队修复 `B-01`~`B-03`、`P1-01`、`P1-03` 后快速复验放行并按 Zero-Drop 挂载 `P1-02`（选项 A）与 `P2-01`~`P2-04`；后续跟踪 `T-0018` 补齐雨云 ROS 实例级高权防删边界、套餐成本估算与 `ADR-004`。
2. **复核移动端交互原型（`T-0022` 移动 B4~B5）**：PC 原型轨已冻结 `handoff/tenant-web-prototype-v1.0 @ 4d67265`，待产品推送移动端原型后按分轨机制复核并触发原型冻结标签。
3. **跟踪 `T-0015`（B2/B3 总攻预备卡）与 `T-0010`（微信真机 PoC）**：核查 `T-0015` 承接的 `T-0009`、`T-0019`、`T-0026`（PC 原型 8 项）、`T-0024` 后续衔接项，以及 `T-0010` 真机实拍（含多机型 JPEG 尾字节实测）落地情况。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase` 并查收飞书看板 `当前接球角色 == 评审专家` 任务（严格遵守白名单校验后精确路径 `git add`，严禁 `git add .`）。
- 本机为 Intel Mac（`x86_64`），无运行中 Docker / MySQL / Redis 且默认无 `.venv` 与前端 `node_modules`；`uv.lock` 中 `cryptography==50.0.0` 无 `macosx_x86_64` 预编译 wheel 会触发 `rustup-init`，可在 `tmp/` 隔离构建 worktree 与 `tmp/.venv`（临时以预编译 `cryptography==48.0.1` 跑通其余锁版本，零改仓内文件，测完即清），外部环境限制须如实标注边界。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；坚持“抓大放小、实证精准、三层跨检”。
