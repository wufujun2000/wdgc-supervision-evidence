# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-09（工程仓 `main` 基于 `1fa95a9` 完成 `T-0009` 分支 `2f2f0e3` 独立复核并放行合入 ／ 协同仓 `main` 水位 `ead3361`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`1fa95a9`（及紧随本次 `T-0009` 报告与交接指针提交；**待技术团队合入 `origin/feat/t0009-tech-debt-and-relock` `@ 2f2f0e3`**）
  - **`T-0009`（`2f2f0e3`）独立复核通过（`Approve with Minor Comments`）**：技术侧已清零 `4ef4d93 §5` 遗留 7 项建议（含新单头迁移 `b4c5d6e7f8a9` 收紧 `RESTRICT` 与 `hazard_code` 注释）、放开 `setting.py` / `upload_util.py` 的 `.mp4`/`.pdf` 与 50MB 上传配置、交付 `DEC-005 §五` 建项自动锁版与 `TenantBaselineRouter` 4 个 `relock` 端点（不改存量节点快照）、清零 `7d1261e` `M-01`~`M-03` 与 `L-01`~`L-02`。专家隔离实跑 Alembic 单头 `b4c5d6e7f8a9`、B6 `--check` 零漂移、seed dry-run 215 条、Ruff 23 文件全绿、17 组核心回归 **`257 passed, 2 skipped, 0 failed`**（真实 MySQL 8.0 与前端构建边界已标注）；登记 2 P1（重点：**`P1-01` B2 须将 `relock` 从 `project_manage` 切换至冻结权码 `tenant_node_ext_manage`**；`P1-02` `RoleService._set_role_menus` 反向域隔离补齐）与 3 P2。已将看板 `T-0009` 转回 `技术团队` 合入 `main` 后交项目负责人关单。
- **协同仓 `main`**：`ead3361`
  - **PRD v3.0 阶段 A 双评审已结案（`T-0013` / `T-0014` 已关闭）**：专家 [`r1-20261208-expert.md`](../../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r1-20261208-expert.md)（`b5a73ea`）与技术 [`r1-20261208-tech.md`](../../../../wdgc-supervision-evidence-collab/reviews/00-prd-v3.0-master/r1-20261208-tech.md)（`7f14cd5`）均已完成第 6 章零漂移校验并按负责人拍板口径与双层表达规范（`AGENTS.md §9`）落盘；当前主线 **`T-0001`** 待产品团队合并修订 PRD 回应 `E-01`~`E-09` & `T-01`~`T-07` 并推进阶段 B 双端原型。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../../AGENTS.md)（第 6/7/8 条）＋ [`协同仓 AGENTS.md`](../../../../wdgc-supervision-evidence-collab/AGENTS.md)（含第 9 节双层表达规范；默认禁读 `reference-materials/`、`reviews/*/_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ 新版 [`RULE-03`](../../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与跨团队任务台：[`STATUS.md`](../../../../wdgc-supervision-evidence-collab/STATUS.md)、飞书跨团队任务看板（`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf` / `table_id: tblGw76nydMg7tTv`）、`DEC-001`~`DEC-004`、`RULE-02`、`RULE-04`
4. **工程仓现行评审索引与最新复核报告**：[`docs/01-review-reports/README.md`](../../01-review-reports/README.md) ＋ [`E-review-t0009-tech-debt-and-relock-2026-12-09.md`](../../01-review-reports/E-review-t0009-tech-debt-and-relock-2026-12-09.md) ＋ [`E-review-g01-node-library-and-migrations-2026-12-07.md`](../../01-review-reports/E-review-g01-node-library-and-migrations-2026-12-07.md)
5. 第二段评审入口：`reviews/00-prd-v3.0-master/`（`r1-20261208-expert.md` / `r1-20261208-tech.md` 均 `open`，待产品 `r1-*-product.md` 回应与阶段 B 原型送审）

## 3. 当前高优未闭环待办（4 条主线，含上线前一票否决门禁）

1. **跟进产品 `T-0001` 第二段 PRD 修订与双端原型复核（`reviews/00-prd-v3.0-master/`）**：复核产品按 `b5a73ea` / `7f14cd5` 拍板口径提交的 `r1-*-product.md` 及 PC/小程序双端原型（阶段 B）。
2. **B2 工程开发与衔接验收追踪**：重点跟踪 `T-0009` 报告 `P1-01`（B2 将 `relock` 由 `project_manage` 切至 `tenant_node_ext_manage` 并对齐 `T-06` 只读边界）、`P1-02`（`RoleService._set_role_menus` 反向域隔离）及对象存储 WORM 选型实测、`T-0010` 微信真机实拍 PoC。
3. **非阻塞补档跟进（`T-0012`）**：`D2 FastapiAdmin 选型 ADR` 补档与测试库只读 `data_inventory.py` 盘点。
4. **`G-01` 正式上线前一票否决门禁（`T-0011`，防遗忘常驻）**：测试期允许 `v0.9-test-sa` 起步且 `409` 未标强门禁不松动；正式生产上线前须核验 215 条 `min_duty_role` 人工定标并由项目负责人签认发布正式基线。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase` 并查收飞书看板 `当前接球角色 == 评审专家` 任务（工程仓保留未跟踪 `.workbuddy-ai/`，提交时严禁 `git add .`）。
- 本机无运行中 Docker / MySQL / Redis 且默认无 `.venv` 与前端 `node_modules`：可在 `tmp/` 隔离构建只读测试 worktree 与 `--only-binary :all:` venv（测完即清），外部环境限制须如实标注边界。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；坚持“抓大放小、实证精准、三层跨检”。
