# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-25（完成 `T-0032` B3-A 证据媒体核心分支 `origin/feature/T-0032-b3a-evidence-core@26af94d` 独立复核并按 **`Request Changes`** 退回 `技术团队` 一并清零 2 P0 / 1 P1 / 1 组 3 项 P2）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`fec5f67`（`T-0030` 迁移漂移收敛已补守卫合入 `main`）＋ 本次 `T-0032` 专家独立复核报告提交（`E-review-t0032-b3a-evidence-core-2026-12-25.md`）
  - **`T-0032` 独立复核退回返修（`Request Changes`，2 P0 / 1 P1 / 1 组 3 项 P2）**：核验 `origin/feature/T-0032-b3a-evidence-core@26af94d`（对比 `origin/main@fec5f67`，单提交 44 文件 `+5852 / -251`）。六项重点 4 PASS（`ADR-004` 解耦、`EX-11` 拦截、19 迁移单头 `a9b0c1d2e3f4` / 48 列零漂移、`evidence_contract`/`RULE-03` 零改动且不冒充 `T-0028` 锁闭环），2 FAIL：**`E-P0-01`**（`seal_media` 漏 `created_id == user_id` 校验导致横向越权固化并穿透 `E-03.3` 与 `SA` 隔离）、**`E-P0-02`**（`_cleanup_expired` 漏 `remote_uploading` 孤儿临时文件回收），另检出 **`E-P1-01`**（`create_draft`/`seal_media` 缺节点终态与 `pending_rectify` 跨 `SA` 拦截）及 **`E-P2-01`**（`_no_store_error` 去重分级、MySQL `json_valid` 守卫、上传 `commit()` 失败 `_unlink`）。按 2026-12-25 负责人拍板，**本轮全部一并清零，争取复验零遗留直放、不留 Zero-Drop 尾项**。已转球 `技术团队`（`进行中`）。
  - **`T-0030` 已合入 `main`（`fec5f67`）**：补齐 SQLite 守卫后已合入（免二审）。
- **协同仓 `origin/main`**：`503f48b`（已于 2026-12-24 阶段性特批同步移动原型批次 B4，`product/prd/` 与 `baseline/` 零改动；待 `T-0022` 整端完工后统一送审，阶段接收卡 `T-0033` 在负责人待接手）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`task-board-protocol.md §4.5/§4.6`
4. **工程仓最新复核报告**：[`E-review-t0032-b3a-evidence-core-2026-12-25.md`](../../01-review-reports/E-review-t0032-b3a-evidence-core-2026-12-25.md) ＋ [`E-review-t0030-migration-drift-2026-12-22.md`](../../01-review-reports/E-review-t0030-migration-drift-2026-12-22.md) ＋ [`E-review-t0010-device-poc-2026-12-21.md`](../../01-review-reports/E-review-t0010-device-poc-2026-12-21.md) ＋ [`E-review-t0018-double-layer-upload-recheck-2026-12-18.md`](../../01-review-reports/E-review-t0018-double-layer-upload-recheck-2026-12-18.md)
5. 移动端原型评审入口：`reviews/00-prd-v3.0-master/`（待 `T-0022` B4~B5 整端送审）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **复验 `T-0032`（P0 阻塞主线，`进行中 / 技术团队`）**：待技术团队基于原分支 `feature/T-0032-b3a-evidence-core` 增量清零 `E-P0-01`/`E-P0-02`/`E-P1-01`/`E-P2-01`（含新增回归、`tech_self_check.py --base origin/main` 及 MySQL `json_valid` 实证）转回后执行快速复验，目标零遗留 **`Approve`** 放行合入 `main`。
2. **跟踪 `T-0028`（P1 生产凭证隔离门禁）**：无锁权限上传凭证、独立锁服务、常规竣工自动转固定期（取较晚值防倒填兜底）与雨云工单核验；未闭环前严禁生产上线。
3. **跟踪移动原型 `T-0022`（P0，`进行中 / 产品团队`）及阶段接收卡 `T-0033`（P1，`待接手 / 项目负责人`）**，以及预备总清单 **`T-0015`**（共 39 条，部分已拆至 `T-0032` 实施）。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对目标仓执行 `git pull --rebase` 并查收飞书看板；工程仓提交前须跑通 `review-sop.md §5` 白名单脚本并按精确路径 `git add`，严禁 `git add .`。
- 当前为 Linux 工作站，本地无 `src/backend/.venv`（缺 `sqlalchemy`/`alembic`/`pydantic`/`pytest`/`fastapi`/`boto3`/`pymysql`/`ruff`），无运行中 MySQL/Redis/微信开发者工具/物理真机/ROS 凭据；评审以静态只读实证与独立 AST/SHA256 校验为主，外部未复跑边界须如实标注。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录（含 `docs/99-session-handoff/tech/`）。
