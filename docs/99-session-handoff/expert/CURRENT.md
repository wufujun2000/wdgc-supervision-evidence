# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-26（完成 `T-0036` B3-B 后端收口分支 `origin/feat/t0036-b3b-compliance-and-pre-fe-apis@fbb034f` 首轮独立复核并按负责人拍板方案 A 出具 **`Request Changes`**，已退回 `技术团队` 返修）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`d677c21`（`T-0032` 已合入 `main`，Alembic 单头 `a9b0c1d2e3f4`）＋ 本次 `T-0036` 首轮 `Request Changes` 报告提交（[`E-review-t0036-b3b-compliance-and-pre-fe-apis-2026-12-26.md`](../../01-review-reports/E-review-t0036-b3b-compliance-and-pre-fe-apis-2026-12-26.md)）
  - **`T-0036` 首轮独立复核退回返修（`Request Changes`，1 Blocker / 0 P1 / 2 P2）**：核验 `origin/feat/t0036-b3b-compliance-and-pre-fe-apis@fbb034f`（33 文件 `+5351 / -61`，`merge-tree` 零冲突，20 迁移单头 `b0c1d2e3f4a5`，B6 == `RULE-03` 零漂移，零云端删除/解锁调用）。DoD #1/#2/#3/#5/#6/#7/#8/#9/#10 均 PASS；**`T-0036-E-P0-01`（必清零）**：到期留存判定未落实 `T-0028` DoD #7 拍板的 `max(actual_completion_date, 项目最后一条已固化证据 B302 日期) + 3/5年` 防倒填兜底公式，倒填历史竣工日期可提前逻辑销毁当日新证；建议返修顺手收口 `T-0036-E-P2-01`（下载报错 `no-store`、`package_sha256` 空值 fail-closed、`commit()` 异常清理临时文件）；`T-0036-E-P2-02`（未传 `duty_tag` 内存分页优化）不强求本次改动。已转球 `技术团队`（`待接手`）原分支返修并过二轮内审后快速复验。
- **协同仓 `origin/main`**：`f9c6691`（三轨全部冻结定稿：`handoff/00-prd-v3.0-master-text-v1.1 @ 3ce2779`、`handoff/tenant-web-prototype-v1.0 @ 4d67265`、`handoff/mp-app-prototype-v1.0 @ 65919f8`；移动原型双审 `T-0034`/`T-0035` 与 `T-0022` 已关单，6 项非阻塞遗留挂载 `T-0015 #41~#46`）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)（含 §六 `@ c909fe3`）＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`RULE-04`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/04-现场采集技术指引、法定履约单据与出证口径.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓最新评审报告**：[`E-review-t0036-b3b-compliance-and-pre-fe-apis-2026-12-26.md`](../../01-review-reports/E-review-t0036-b3b-compliance-and-pre-fe-apis-2026-12-26.md) ＋ [`E-review-t0032-b3a-evidence-core-recheck-2026-12-25.md`](../../01-review-reports/E-review-t0032-b3a-evidence-core-recheck-2026-12-25.md) ＋ [`E-review-t0032-b3a-evidence-core-2026-12-25.md`](../../01-review-reports/E-review-t0032-b3a-evidence-core-2026-12-25.md)
5. 架构与存储边界：[`ADR-004-rainyun-ros-storage-and-key-layout.md`](../../03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md)

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **复验 `T-0036`（P0，`待接手 / 技术团队`）**：待技术团队在原分支 `feat/t0036-b3b-compliance-and-pre-fe-apis` 补齐 `E-P0-01`（防倒填取较晚值兜底＋倒填 `2020-01-01` 拦 `409 EX-16` 对抗单测）及建议顺手收口 `E-P2-01`，重跑门禁与回归并完成二轮内审后转回 `评审专家` 快速复验放行。
2. **跟踪 `T-0028`（P1 生产凭证隔离门禁）**：无锁权限上传凭证、独立锁服务、常规竣工自动转固定期（取较晚值防倒填兜底＋`has_defect` 全量永久保底）与雨云工单核验；未闭环前严禁生产上线。
3. **跟踪预备总清单 `T-0015`**：待 `T-0036` 合入解锁后推进 PC 企业端/微信小程序正式工程化、契约自然升级措辞修正及企业认证小程序上线前真机补测。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对目标仓执行 `git pull --rebase` 并查收飞书看板；工程仓提交前须跑通 `review-sop.md §5` 白名单脚本并按精确路径 `git add`，严禁 `git add .`（当前 `origin` 为 HTTPS，推送改用 SSH URL 临时直推而不改 `.git/config`）。
- 当前为 Linux 工作站，本地无 `src/backend/.venv`（缺 `fastapi`/`sqlalchemy`/`pydantic`/`alembic`/`pytest`/`ruff`/`openpyxl`），无运行中 MySQL/Redis/ROS 凭据；评审以静态只读实证与独立 AST/SHA256 校验为主，外部未复跑边界须如实标注。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录（含 `docs/99-session-handoff/tech/`）。
