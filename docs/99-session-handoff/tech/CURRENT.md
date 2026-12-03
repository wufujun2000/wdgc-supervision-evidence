# 技术团队会话交接指针（CURRENT）

> **维护归属**：仅限**技术开发团队 Agent** 覆写更新（专家侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/03-architecture/`、`docs/01-review-reports/`）。  
> **最后更新**：2026-12-03（对应工程仓分支 `feat/hardening-and-dec005-prep` ／ 协同仓 `main`）

---

## 1. 当前双仓水位与活跃分支

- **工程仓活跃分支**：`feat/hardening-and-dec005-prep`（基于 `main` `bf4fec0`，已完成阶段一安全加固＋双端修复与阶段二 `DEC-005` `D-01~D-05`；Alembic 单头 `e1f2a3b4c5d6`；B6 契约版本 `2026-12-03-dec005-v2`，SSOT 指纹 `69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`）。
- **验证证据**：[`docs/05-verification/hardening-and-dec005-prep-verification-2026-12-03.md`](../05-verification/hardening-and-dec005-prep-verification-2026-12-03.md)（全量后端 SQLite `857 passed, 14 skipped`、`alembic heads` 单头、`--check` 零漂移、`platform-web` 51/51 + build、`mp-app` `mp-weixin` + `h5` build 通过；未执行真机微信测试与真实 MySQL 本次重跑）。
- **协同仓 `main`**：已按 `51daf2f` 对齐 `DEC-005`，并将在推送后更新 `STATUS.md` 第 4 节里程碑（**未直接覆盖 `RULE-03` 只读副本，待专家复核后再覆盖同步**）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`AGENTS.md`](../../AGENTS.md) 与协同仓 [`AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)
2. 最新最高业务裁决：协同仓 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)
3. 专项单与本次验收报告：[`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](../01-review-reports/E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)、[`hardening-and-dec005-prep-verification-2026-12-03.md`](../05-verification/hardening-and-dec005-prep-verification-2026-12-03.md)
4. 新版 B6 契约生成物：[`docs/07-contracts/prd-v3-ch6-evidence-contract.md`](../07-contracts/prd-v3-ch6-evidence-contract.md)
5. 全局看板与配置规范：协同仓 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)、[`dual-environment-configuration-design.md`](../03-architecture/dual-environment-configuration-design.md)

## 3. 当前高优未闭环待办（4 条）

1. **提请专家复核 `feat/hardening-and-dec005-prep`**：复核阶段一/二与新版 B6 契约（`2026-12-03-dec005-v2`），`Approve` 后合并 `main` 并同步覆盖协同仓 `RULE-03` 只读副本。
2. **B2/B3 证据上传直传接口**：注意原生 `setting.py` 仍限 10 MB 且缺 `.mp4` / `video/mp4`，B2/B3 需建设分片上传（2 MB/片、>5 MB 分片）及流式 `SHA256` + UTC 毫秒固化接口，并补真机微信小程序实拍压测。
3. **跨仓产品协同**：跟进协同仓 `01-tenant-identity-auth` `r2` 联审闭环与 PRD 第二段接入新契约。
4. **MySQL 实跑与真机 PoC**：后续合入前或专项轮次在真实 MySQL 3307（`TEST_MYSQL_URL`）复跑 14 个 skipped 并发用例。

## 4. 本机 / 运行环境注意事项

- 未获当次明确授权禁止对真实库执行 `scripts/reset_test_data.py --execute`；本机工程仓存在 4 个未跟踪前端 `.env*` 文件勿触碰提交，环境边界见 [`docs/development-environment-setup.md`](../development-environment-setup.md)。
- 严守目录隔离：`docs/06-collaboration/` 已冻结、`docs/99-session-handoff/expert/` 不读不改、协同仓 `reference-materials/` 默认不扫原件。
