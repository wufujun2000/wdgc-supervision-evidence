# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-27（完成 `T-0037` 小程序正式工程化分支 `origin/feat/t0037-mp-app-engineering@250386a` 首轮独立复核并按负责人拍板出具 **`Request Changes`** 报告，退回技术团队返修 2 P0 + 3 P1 + 3 P2）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`26baa03`（`T-0036` 已 `--no-ff` 合入收口，Alembic 单头 `b0c1d2e3f4a5`，一期全部业务后端 API 100% 封顶并已关单）＋ 本次 `T-0037` 首轮 **`Request Changes`** 报告提交（[`E-review-t0037-mp-app-engineering-2026-12-27.md`](../../01-review-reports/E-review-t0037-mp-app-engineering-2026-12-27.md)）
  - **`T-0037` 首轮独立复核退回返修（`Request Changes`，2 P0 / 3 P1 / 3 P2）**：核验 `origin/feat/t0037-mp-app-engineering@250386a`（`e214412` → `328e137` → `250386a`，142 文件 `+11257 / -11518`，`merge-tree` 零冲突，受保护目录零改动）。检出阻塞项 `T-0037-E-P0-01`（201 条 `P` 类节点在 `P-MP-05` 无法录视频）与 `T-0037-E-P0-02`（`P-MP-04` `V` 类节点放宽为仅 1 照无视频即可闭环），High `E-P1-01`（多文号纸质单据逗号拼接触发后端 `400`）、`E-P1-02`（`e2e_mp_admin` 无任命权管理员选项目调 `listProjectMembers` 触发 `403` 卡死）、`E-P1-03`（空白作废前端漏校 `created_id` 与 `draft` 媒体），Low `E-P2-01`~`03`。已转球 `技术团队`（`待接手`）在原分支追加增量修复提交后复验。
- **协同仓 `origin/main`**：`349dbdd`（三轨冻结定稿：`handoff/00-prd-v3.0-master-text-v1.1 @ 3ce2779`、`handoff/tenant-web-prototype-v1.0 @ 4d67265`、`handoff/mp-app-prototype-v1.0 @ 65919f8`；`STATUS.md` 已刷新 `T-0036` 后端收口状态，本次零改动）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)（含 §四 / §六 `@ c909fe3`）＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`RULE-04`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/04-现场采集技术指引、法定履约单据与出证口径.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓最新评审报告**：[`E-review-t0037-mp-app-engineering-2026-12-27.md`](../../01-review-reports/E-review-t0037-mp-app-engineering-2026-12-27.md) ＋ [`E-review-t0036-b3b-compliance-and-pre-fe-apis-recheck-2026-12-27.md`](../../01-review-reports/E-review-t0036-b3b-compliance-and-pre-fe-apis-recheck-2026-12-27.md)
5. 架构与存储边界：[`ADR-004-rainyun-ros-storage-and-key-layout.md`](../../03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md)

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **返修复验 `T-0037`（P0 主线，`待接手 / 技术团队`，已退回返修）**：待技术团队在 `feat/t0037-mp-app-engineering` 基于 `250386a` 增量修复 `E-P0-01`/`E-P0-02`（必改）及建议同轮清零的 `E-P1-01`~`03`、`E-P2-01`~`03`，补齐回归与自审后转回 `评审专家` 复验；专家 `Approve` 后再 `--no-ff` 合入 `main`。
2. **跟踪 `T-0028`（P1 生产凭证隔离门禁）**：无锁权限上传凭证、独立锁服务、常规竣工自动转固定期（取较晚值防倒填兜底＋`has_defect` 全量永久保底）与雨云工单核验；未闭环前严禁生产上线。
3. **跟踪预备总清单 `T-0015`**：待 `T-0037` 收口后推进 PC 企业端（14 页）正式工程化、契约自然升级措辞修正及企业认证小程序上线前真机补测（`#35`）。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对目标仓执行 `git pull --rebase` 并查收飞书看板；工程仓提交前须跑通 `review-sop.md §5` 白名单脚本并按精确路径 `git add`，严禁 `git add .`（如 `origin` HTTPS 推送受阻，改用 SSH URL 临时直推而不改 `.git/config`）。
- 当前为 Linux 工作站，本地有 Node `v26.15.1`（`--experimental-strip-types` 可独立验证纯 TS 工具），无 `pnpm`/`src/mp-app/node_modules`/`src/backend/.venv`，无运行中 MySQL/Redis/ROS 凭据与微信开发者工具；未覆盖边界须如实标注。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录（含 `docs/99-session-handoff/tech/`）。
