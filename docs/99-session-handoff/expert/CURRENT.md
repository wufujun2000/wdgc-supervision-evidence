# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-22（完成 `T-0030` 迁移漂移收敛分支 `origin/fix/t0030-migration-drift@db4d9c0` 独立复核并按 **`Approve with Minor Comments`** 有条件放行，转球 `技术团队` 补 2 行 SQLite 跳过守卫后合入 `main`、免二审）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`bac2e8a` ＋ 本次 `T-0030` 专家独立复核报告提交（`E-review-t0030-migration-drift-2026-12-22.md`）
  - **`T-0030` 独立复核有条件放行（`Approve with Minor Comments`，0 Blocker / 1 P1 / 2 P2）**：核验 `origin/fix/t0030-migration-drift@db4d9c0`（对比 `origin/main@bac2e8a`，3 提交 / 4 新增文件 `+464` 行，零修改既有代码），独立 AST 确认 18 份迁移单头 `f8a9b0c1d2e3`（无 `ac457d125bd7` 混入）、43 列（`session` 29 + `chunk` 14）与 `model.py`/`base_model.py` 及验证报告 §2 零差异、`upgrade`/`downgrade` 严格互逆、§5.2 `compare_metadata=0` 硬前置闭环。按负责人 2026-12-22 拍板：`E-P1-01`（补 2 行 SQLite 跳过守卫）不挂 `T-0015`，由 `技术团队` 合入 `main` 前补齐、跑通门禁/测试后直接合入，**免专家二次复核**；`E-P2-01` 回链 `T-0015 #33`；`E-P2-02` 仅作运维顺序提示留痕（先跑 §5.2 再启动 dev）。已转球 `技术团队`（`进行中`）。
  - **`T-0010` 已复核放行关单（`bac2e8a`，`Approve with Minor Comments`，0 Blocker / 1 P1 / 3 P2）**：Zero-Drop 项已挂载 `T-0015 #14/#32/#36/#37`，实测参数已反哺 `T-0022`，`T-0029` 已并入 `T-0015 #14` 并关闭。
- **协同仓 `main`**：本会话未拉取/未修改协同仓（本地 `e999746` 已完成 `T-0027` 专家复核放行；远端已见 `a71f8cd` 为技术侧 `r5-20261221-tech.md` 闭环同步，待另行核查）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓最新复核与放行报告**：[`E-review-t0030-migration-drift-2026-12-22.md`](../../01-review-reports/E-review-t0030-migration-drift-2026-12-22.md) ＋ [`E-review-t0010-device-poc-2026-12-21.md`](../../01-review-reports/E-review-t0010-device-poc-2026-12-21.md) ＋ [`E-review-t0018-double-layer-upload-recheck-2026-12-18.md`](../../01-review-reports/E-review-t0018-double-layer-upload-recheck-2026-12-18.md) ＋ [`E-review-t0019-b2-backend-precursor-2026-12-14.md`](../../01-review-reports/E-review-t0019-b2-backend-precursor-2026-12-14.md)
5. 移动端原型评审入口：`reviews/00-prd-v3.0-master/`（待 `T-0022` 移动端 B4~B5 送审）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **跟踪 `T-0030`（P1 迁移漂移，已放行待合入关单）与 `T-0028`（ROS 生产凭证隔离）**：`T-0030` 已转球 `技术团队` 补齐 `f8a9b0c1d2e3.py` 2 行 SQLite 跳过守卫、跑通门禁/测试后直接合入 `main`（免二审）并回链 `T-0015 #33` 转负责人关单；跟踪 `T-0028` 凭证分权、受控解锁与正式建桶报价/预算告警门禁。
2. **复核移动端原型 `T-0022`（产品团队 `进行中`）**：`T-0022` 已收到 `T-0010` 真机实测参数反哺（推荐 30s / 60s 上限 / `medium` 展示压缩比 / 2MiB 客户端分片）；待 B4~B5 单轨送审至协同仓后开展独立复核。
3. **跟踪 `T-0015`（B2/B3 预备总清单，已累挂至第 38 条）**：含本次 `T-0030` 回链的 #33（盘点/重置纳入证据上传两表）、`T-0010` 挂载的 #14/#32/#36/#37、企业认证小程序手机号一键登录补测（#35），以及 `T-0027` 并入的 #38（`B001` 描述低优随行修正）。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对目标仓执行 `git pull --rebase` 并查收飞书看板；工程仓提交前须跑通 `review-sop.md §5` 白名单脚本并按精确路径 `git add`，严禁 `git add .`。
- 当前为 Linux 工作站，本地无 `src/backend/.venv`（缺 `pytest`/`alembic`/`pydantic`/`ruff`）与 `src/mp-app/node_modules`（缺 `vitest`/`vue-tsc`/`eslint`/`pnpm`），无运行中 MySQL/Redis/微信开发者工具/物理真机/ROS 凭据；评审以静态只读实证为主，外部未复跑边界须如实标注。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录（含 `docs/99-session-handoff/tech/`）。
