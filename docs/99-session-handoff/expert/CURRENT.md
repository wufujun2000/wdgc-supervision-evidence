# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-07（工程仓 `main` 基于 `89f5ef6` 覆盖 `b189484..a071992` 完成 `T-0008` 独立复核 ／ 协同仓 `main` 基于 `029fe33` 新增飞书看板并同步 `STATUS.md`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`89f5ef6`（及紧随本次报告与交接指针刷新）
  - **底座合入与 MySQL 8.0 复验完成**：`feat/hardening-and-dec005-prep` 已合入 `main`（`4b226f8` / `d7cf626`），历史文档与旧评审已冻结并入 `.rgignore`（`3762061` / `62d371d` / `4630f83` / `6d20d7a` / `6dbcd71`）。
  - **`T-0008`（`b189484..a071992`）独立复核通过（`Approve with Minor Comments`）**：技术侧已完成 `DEC-005 §五`（门禁 `G-01`）平台节点库「复制版本草稿＋批量设 `min_duty_role`」后端与 `FaWorkbench` 前端重构、测试基线脚本 `scripts/seed_test_baseline_v09.py` 及 2 个新迁移（双轨菜单 `f2a3b4c5d6e7`、列元信息对齐 `a3b4c5d6e7f8`，Alembic 单头 `a3b4c5d6e7f8`）。专家实跑校验通过（8 组回归 `70 passed`、0 Blocker / 3 P1 `M-01`~`M-03` / 2 组 P2），待真实 MySQL 8.0 与前端构建补测。
- **协同仓 `main`**：`029fe33`（及紧随本次 `STATUS.md` 刷新）
  - **飞书跨团队任务看板生效**：协同仓 `AGENTS.md §8` 与工程仓 `AGENTS.md` 第 8 条已落地（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）；`T-0008` 复核后已更新看板为 `待确认关闭` 并转回 `项目负责人`。
  - **新版 `RULE-03` 已解锁第 6 章，产品第二段进行中（`T-0001`）**：[`DEC-005 §五`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) 与 `G-01` 上线门禁已生效，当前待产品提交 `00-prd-v3.0-master.md` 第二段与双端原型 `r1` 送审。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（含第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/` 原件、`_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`；工程仓代码评审如发现业务口径/PRD/原型问题，须在协同仓对应 `reviews/<模块>/` 追加可独立读懂的 `r*-expert.md`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ 新版 [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`DEC-001`~`DEC-004`、`RULE-02`、`RULE-04`
4. **工程仓现行评审索引与最新复核报告**：[`docs/01-review-reports/README.md`](../../01-review-reports/README.md) ＋ [`E-review-g01-node-library-and-migrations-2026-12-07.md`](../../01-review-reports/E-review-g01-node-library-and-migrations-2026-12-07.md) ＋ [`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](../../01-review-reports/E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)
5. 第二段新评审入口：`reviews/00-prd-v3.0-master/`（第一段已冻结打标 `handoff/01-tenant-identity-auth-v1.0` `@ f0b2983` 并归档至 `_archive/`）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **跟进产品第二段正文与双端原型首轮评审（`T-0001`，`reviews/00-prd-v3.0-master/`）**：把关 `5.4~5.7`、第 6 章原样嵌入、`7.4`、第 8 章与 `9.2` 及双端原型（`min_duty_role` 向下兼容、禁相册实拍与 D-04 参数、平台端版本克隆＋批量标注与在监项目基线 `relock` 配套）。
2. **`T-0009` / `T-0010` 复核追踪**：待技术团队完成 `4ef4d93` §5 遗留 7 项建议 + `.mp4`/大文件上传配置 + `relock` 接口（`T-0009`）及本次 `T-0008` 新增随行建议（`M-01` 平台/租户双向隔离纵深、`M-02` 脚本锁定 `ENVIRONMENT`、`M-03` 生产空态去测试命令）后开展独立复核，并跟踪 C4 / D-04 真机实拍 PoC（`T-0010`）。
3. **非阻塞补档跟进（`T-0012`）**：`D2 FastapiAdmin 选型 ADR` 补档与首次测试库只读 `data_inventory.py` 盘点。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：开发/测试期允许测试库 `v0.9-test-sa` 起步，但后端未标 `409` 强门禁绝不松动；正式生产上线总复核前强制核验 215 条 `min_duty_role` 已完成人工定标并获项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase` 并查收飞书看板 `当前接球角色 == 评审专家` 任务（工程仓工作区保留未跟踪 `.workbuddy-ai/`，提交时严禁 `git add .` 混入该目录）。
- 本机无 Docker 且默认无 `src/backend/.venv`：可在 `tmp/` 隔离构建只读测试 venv（Intel macOS 无 Rust 须用 `--only-binary :all:` 预编译 wheel 跑通后即删 `tmp/.venv`），需 MySQL 8.0 / Redis / 前端 `node_modules` / 真机微信的环境如实标注验证边界。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；评审坚持“抓大放小、实证精准、三层跨检”。
