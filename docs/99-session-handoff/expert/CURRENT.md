# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-05（工程仓 `main` 基于 `4630f83` 复核闭环 `01-review-reports/_archive/` 归档 ／ 协同仓 `main` 基于 `7301e71` 刷新看板闭环）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`4630f83`（及紧随本次交接指针刷新）
  - **底座合入与 MySQL 8.0 复验完成**：`feat/hardening-and-dec005-prep` 已合入 `main`（`4b226f8`），技术侧并在真机 MySQL 8.0 复验中补修迁移 `e1f2a3b4c5d6` 外键超长截断（`d7cf626`），3 组 MySQL 回归 `12 passed`。
  - **历史文档冻结与评审边界收口**：`docs/02-prd/` 已冻结并入 `.rgignore`（`3762061`）；10 份 PRD v1.0~v2.5 时期旧评审报告已 100% 纯 `git mv` 归档至 `docs/01-review-reports/_archive/` 并入 `.rgignore`，`docs/01-review-reports/README.md` 与 `AGENTS.md` 第 7 条已落盘并通过专家复核（`62d371d` / `4630f83`）。
- **协同仓 `main`**：`7301e71`（及紧随本次 `STATUS.md` 闭环刷新）
  - **新版 `RULE-03` 已同步解锁第 6 章**：已按工程仓 `main`（`d7cf626`）镜像覆盖 [`RULE-03`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)（`a442c67`，版本 `2026-12-03-dec005-v2`，SSOT 指纹 `69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`），正式解锁产品在 [`00-prd-v3.0-master.md`](../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md) 原样嵌入第 6 章并推进第二段及双端原型送审。

## 2. 下一会话必读入口（5 个）

1. 双仓规则与禁读红线：[`工程仓 AGENTS.md`](../../AGENTS.md)（含第 6/7 条）＋ [`协同仓 AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)（默认禁读 `reference-materials/` 原件、`_archive/`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/` 与 `docs/99-session-handoff/tech/`；工程仓代码评审如发现业务口径/PRD/原型问题，须在协同仓对应 `reviews/<模块>/` 追加可独立读懂的 `r*-expert.md`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ 新版 [`RULE-03`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md) ＋ [`00-prd-v3.0-master.md`](../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与历史基线：[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)、`DEC-001`~`DEC-004`、`RULE-02`、`RULE-04`
4. **工程仓现行评审索引与最新放行报告**：[`docs/01-review-reports/README.md`](../01-review-reports/README.md) ＋ [`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](../01-review-reports/E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)
5. 第二段新评审入口：`reviews/00-prd-v3.0-master/`（第一段已冻结打标 `handoff/01-tenant-identity-auth-v1.0` `@ f0b2983` 并归档至 `_archive/`）

## 3. 当前高优未闭环待办（3 条主线）

1. **跟进产品第二段正文与双端原型首轮评审（`reviews/00-prd-v3.0-master/`）**：把关 `5.4~5.7`、第 6 章原样嵌入、`7.4`、第 8 章与 `9.2` 及双端原型（`min_duty_role` 向下兼容、禁相册实拍与 D-04 参数）。
2. **B2/B3 复核追踪**：复验 `4ef4d93` §5 登记的 7 项非阻塞随行建议（`lock_version` 乐观锁、`unfreeze` Owner 校验、`B304` 细粒度校验等）及前端构建 / 微信物理真机实拍 PoC 补测。
3. **非阻塞补档跟进**：`D2 FastapiAdmin 选型 ADR` 待技术负责人择机落盘。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase`（工程仓工作区保留未跟踪 `.workbuddy-ai/`，提交时严禁 `git add .` 混入该目录）。
- 本机无 Docker 且默认无 `src/backend/.venv`：可在 `tmp/` 隔离构建只读测试 venv（Intel macOS 无 Rust 须用预编译 wheel 跑通后即删 `tmp/` 缓存），需 MySQL 8.0 / Redis / 真机微信的环境标注验证边界。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；评审坚持“抓大放小、实证精准、三层跨检”。