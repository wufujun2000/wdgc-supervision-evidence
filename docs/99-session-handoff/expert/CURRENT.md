# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-18（完成 `T-0024` 五项返修分支 `e2557fd` 快速独立复验并裁定 **`Approve with Minor Comments` 放行合入**；协同仓 `STATUS.md` 同步更新）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`c108e98` ＋ 本次 `T-0024` 复验放行报告（**放行 `origin/feat/t0018-double-layer-upload-recheck @ e2557fd` 零冲突快进合入 `main`**）
  - **`T-0024`（`e2557fd`）快速独立复验放行（`Approve with Minor Comments`，0 Blocker / 0 新增 P1）**：原 5 项返修必清（`B-01` `OperationLogRoute` 跳过 `octet-stream` 与 64KiB+1 有界流防改头绕过、`B-02` `complete` 15m 超时 + `completeOnceWithRefresh` 先 GET 刷新 + 后端 HTTP 502、`B-03` ES6 `new Promise` 清零 `withResolvers`、`P1-01` 仅在监项目写门禁 `409 PROJECT_WRITE_FORBIDDEN_IN_STATUS` 且保留 `get`/`abort`、`P1-03` JPEG 末 64KB 窗口校验 EOI）**5/5 实证闭环**（顺手关闭 `P2-02` 恢复 `cancel()`）。专家隔离实跑 `tech_self_check` PASS、`39 passed` + 操作日志安全回归 `4 passed` + `B-01` 探针 `0` 告警、`vitest 23 passed` + `vue-tsc` + `eslint` PASS、`withResolvers` **0 命中**。待技术团队合入 `main`、将 5 项非阻塞延后事项（已拍板 `P1-02` 选项 A ＋ `P2-01`~`P2-04`）写入 **`T-0015` DoD**（`P1-02` 与 `T-0018` 双向锚定）并刷新 `STATUS.md` 后提请关单。
  - **2026-12-18 负责人拍板同步**：`P1-02` 采用**选项 A（物理解耦）**；一期**豁免阿里云 OSS 对照，方向锁定雨云 ROS**（`T-0018` 仍保持 `进行中`，待实例级高权边界、套餐成本与 `ADR-004`）。
- **协同仓 `main`**：`c4fa290` ＋ 本次 `STATUS.md` 放行刷新（含 `handoff/00-prd-v3.0-master-text-v1.0 @ b15f9a2` 与 `handoff/tenant-web-prototype-v1.0 @ 4d67265`）

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ 新版 [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓最新复核与放行报告**：[`E-review-t0018-double-layer-upload-recheck-2026-12-18.md`](../../01-review-reports/E-review-t0018-double-layer-upload-recheck-2026-12-18.md) ＋ [`E-review-t0018-double-layer-upload-2026-12-18.md`](../../01-review-reports/E-review-t0018-double-layer-upload-2026-12-18.md) ＋ [`E-review-t0019-b2-backend-precursor-2026-12-14.md`](../../01-review-reports/E-review-t0019-b2-backend-precursor-2026-12-14.md)
5. 移动端原型评审入口：`reviews/00-prd-v3.0-master/`（待 `T-0022` 移动端 B4~B5 送审）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **跟踪 `T-0024` 合入关单与 `T-0018` 定案**：确认技术团队将 `e2557fd` 合入 `main` 并把 `P1-02`（选项 A）+ `P2-01`~`P2-04` 挂载至 `T-0015` DoD（`P1-02` 双向锚定 `T-0018`）；跟踪 `T-0018` 补齐雨云 ROS 实例级高权防删边界、套餐成本估算与 `ADR-004`。
2. **复核移动端交互原型（`T-0022` 移动 B4~B5）**：PC 原型轨已冻结 `handoff/tenant-web-prototype-v1.0 @ 4d67265`，待产品推送移动端原型后按分轨机制复核并触发原型冻结标签。
3. **跟踪 `T-0015`（B2/B3 总攻预备卡）与 `T-0010`（微信真机 PoC）**：核查 `T-0015` 承接的 `T-0009`、`T-0019`、`T-0026`、`T-0024` 全部延续项，以及 `T-0010` 真机实拍（含多机型 JPEG 尾字节实测）落地情况。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase` 并查收飞书看板 `当前接球角色 == 评审专家` 任务（严格遵守白名单校验后精确路径 `git add`，严禁 `git add .`）。
- 本机为 Intel Mac（`x86_64`），无运行中 Docker / MySQL / Redis 且默认无 `.venv` 与前端 `node_modules`；`uv.lock` 中 `cryptography==50.0.0` 无 `macosx_x86_64` 预编译 wheel 会触发 `rustup-init`，可在 `tmp/` 隔离构建 worktree 与 `tmp/.venv`（临时以预编译 `cryptography==48.0.1` 跑通其余锁版本，零改仓内文件，测完即清），外部环境限制须如实标注边界。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；坚持“抓大放小、实证精准、三层跨检”。
