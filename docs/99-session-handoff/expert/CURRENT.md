# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-21（完成 `T-0010` 双端真机联调 `77194fe..794da0b` 独立复核并按 **`Approve with Minor Comments`** 放行关单；本会话严格隔离未触碰协同仓与 `T-0027`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`794da0b` ＋ 本次 `T-0010` 专家独立复核报告提交（`E-review-t0010-device-poc-2026-12-21.md`）
  - **`T-0010` 独立复核放行关单（`Approve with Minor Comments`，0 Blocker / 1 P1 / 3 P2）**：核验 `8d29bf2..794da0b`（2 提交 / 27 文件），确认共享存储源 `get_active_source_for_evidence()`、`/mp-password-login` 分流、跨构造器 `Uint8Array` 哈希、`stat` 真实字节 fail-closed、白名单脱敏与报告 6 组样本算术 5/5 PASS；Alembic 源码保持 17 份迁移单头 `e7f8a9b0c1d2`（无 `ac457d125bd7` 混入）。按负责人拍板完成 Zero-Drop：`E-P1-01`（上线前下线 `evidence-poc` 诊断页，联动 #14）、`E-P2-01`（刷新 #32 锚点）、`E-P2-02`（拍照接入 `stat`）挂载 **`T-0015` DoD（#32/#36/#37）**，`E-P2-03`（31 vs 33 笔误）留痕不返工（Won't Fix）；实测参数已反哺 **`T-0022`**；衍生卡 **`T-0030`**（P1 迁移漂移）转球 `技术团队`，**`T-0029`**（P2 工单统计 403）并入 `T-0015 #14` 并关闭。
- **协同仓 `main`**：本会话未拉取/未修改协同仓（本地已知 `d913c16`，远端已见 `3ce2779`；**`T-0027`** 由另一会话并行独立评审，避免上下文污染）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓最新复核与放行报告**：[`E-review-t0010-device-poc-2026-12-21.md`](../../01-review-reports/E-review-t0010-device-poc-2026-12-21.md) ＋ [`E-review-t0018-double-layer-upload-recheck-2026-12-18.md`](../../01-review-reports/E-review-t0018-double-layer-upload-recheck-2026-12-18.md) ＋ [`E-review-t0019-b2-backend-precursor-2026-12-14.md`](../../01-review-reports/E-review-t0019-b2-backend-precursor-2026-12-14.md)
5. 移动端原型评审入口：`reviews/00-prd-v3.0-master/`（待 `T-0022` 移动端 B4~B5 送审）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **跟踪 `T-0030`（P1 迁移漂移）与 `T-0028`（ROS 生产凭证隔离）**：跟进 `技术团队` 查清 dev 自动迁移 `ac457d125bd7` 与现有模型/迁移漂移原因并收敛复核；跟踪 `T-0028` 凭证分权、受控解锁与正式建桶报价/预算告警门禁。
2. **复核移动端原型 `T-0022` 及跟进并行会话 `T-0027`**：`T-0022` 已收到 `T-0010` 真机实测参数反哺（推荐 30s / 60s 上限 / `medium` 展示压缩比 / 2MiB 客户端分片）；`T-0027`（PRD r18 与 `ADR-004`/`RULE-03` 复核）由另一独立会话推进。
3. **跟踪 `T-0015`（B2/B3 预备总清单，已累挂至第 37 条）**：含本次挂载的 `E-P1-01`（#36 下线 PoC 页，联动 #14）、`T-0029`（#14 移除工单统计调用）、`E-P2-01`（刷新 #32）、`E-P2-02`（#37 拍照 `stat` 校准）以及企业认证小程序手机号一键登录补测（#35）。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对目标仓执行 `git pull --rebase` 并查收飞书看板；工程仓提交前须跑通 `review-sop.md §5` 白名单脚本并按精确路径 `git add`，严禁 `git add .`。
- 当前为 Linux 工作站，本地无 `src/backend/.venv`（缺 `pytest`/`alembic`/`pydantic`/`ruff`）与 `src/mp-app/node_modules`（缺 `vitest`/`vue-tsc`/`eslint`/`pnpm`），无运行中 MySQL/Redis/微信开发者工具/物理真机/ROS 凭据；评审以静态只读实证为主，外部未复跑边界须如实标注。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录（含 `docs/99-session-handoff/tech/`）。
