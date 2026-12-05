# 技术团队会话交接指针（CURRENT）

> **维护归属**：仅限**技术开发团队 Agent** 覆写更新（专家侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/03-architecture/`、`docs/01-review-reports/`）。  
> **最后更新**：2026-12-05（对应工程仓 `main` `62d371d` ／ 协同仓 `main` STATUS 待专家复核归档）

---

## 1. 当前双仓水位与主线状态

- **文档治理（2026-12-04～05）**：`docs/02-prd/` 已冻结并以 `.rgignore` 屏蔽（`3762061`，同步 `AGENTS.md` 第 6 条）；按专家建议由技术侧将 10 份旧 PRD 评审报告 `git mv` 至 [`docs/01-review-reports/_archive/`](../01-review-reports/README.md) 并屏蔽检索（`62d371d`），**待专家复核确认**。
- **工程仓 `main`**：已通过第三方独立复核 [`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](../01-review-reports/E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)（`4ef4d93` · **`Approve with Minor Comments`**，0 阻塞项），将 `feat/hardening-and-dec005-prep`（`9a7afa2`）合入 `main`（`4b226f8`），并追加 1 行前向修复 `d7cf626`（迁移 `e1f2a3b4c5d6` 第 177 行外键改用 `op.f(...)` 自动截断以适配 MySQL 64 字符标识符上限）。
- **核心基线锚点**：Alembic 单头 `e1f2a3b4c5d6`；新版 B6 契约 `2026-12-03-dec005-v2`（SSOT 指纹 `69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`，原文 SHA256 `1de6154043a95b3c1f698794d70ed1aaada4cc6da40924b7c16b708e70d03bd9`，`--check` 零漂移）。
- **实跑验证证据**：
  - 阶段一/二验收报告 [`hardening-and-dec005-prep-verification-2026-12-03.md`](../05-verification/hardening-and-dec005-prep-verification-2026-12-03.md)（全量 SQLite `857 passed`、`platform-web` 51/51＋build、`mp-app` `mp-weixin`/`h5` build 通过）；
  - `d7cf626` 修复后重跑：`test_migrations.py` + `test_stage2_dec005_readiness.py` `6 passed`，真实 MySQL 8.0（`127.0.0.1:3307` `wdgc_supervision_test`）`alembic upgrade head` 升至 `e1f2a3b4c5d6 (head)`，3 组 MySQL 并发与 B1 套件 **`12 passed in 17.08s`（0 failed, 0 skipped）**；真机微信实拍仍待 B2/B3 PoC。
- **协同仓 `main`**：已按 `d7cf626` 逐字节覆盖新版 `RULE-03` 并刷新 `STATUS.md`，正式解锁产品原样嵌入 `00-prd-v3.0-master.md` 第 6 章。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`AGENTS.md`](../../AGENTS.md) 与协同仓 [`AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)
2. 最新最高业务裁决与新版第 6 章：协同仓 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)、[`RULE-03`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)
3. 放行复核报告与验收报告：[`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](../01-review-reports/E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)、[`hardening-and-dec005-prep-verification-2026-12-03.md`](../05-verification/hardening-and-dec005-prep-verification-2026-12-03.md)
4. B6 契约生成物：[`docs/07-contracts/prd-v3-ch6-evidence-contract.md`](../07-contracts/prd-v3-ch6-evidence-contract.md)
5. 全局看板与双环境配置规范：协同仓 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)、[`dual-environment-configuration-design.md`](../03-architecture/dual-environment-configuration-design.md)

## 3. 当前高优未闭环待办（B2/B3 与专家 `4ef4d93` §5 七项随行建议）

1. **B2/B3 证据上传直传与微信真机 PoC**：建设分片上传（2 MB/片、>5 MB 分片；解除 `setting.py` 10 MB 与 `.mp4` 限制）、流式 `SHA256` + UTC 毫秒固化接口，并在物理真机补齐 30s/60s 录像码率、纸质翻拍清晰度与弱网续传实测。
2. **专家 `4ef4d93` §5.1 中优建议（4 项，B2/B3 证据落库前补齐）**：
   - `biz_project_node` 状态流转（`submit_project_node` / `rectify_close_project_node`）将 `lock_version` 落到条件乐观锁更新（`rowcount != 1` 返 `409`）；
   - `EnterpriseService.unfreeze` 校验 Owner 账号及成员有效态 + `PlatformUserAdminService.change_user_status` 补写后 `NOT EXISTS` 复核；
   - `MediaEvidenceMeta` `B304` 校验收严（文件名 `yyyyMMddHHmmssSSS` 与 `B007` 毫秒一致；`B105="QZ"` 等漏带文件名附加标识时拦截）；
   - 评估将 `biz_project_node` / `biz_project_node_review` 外键 `ondelete="CASCADE"` 改 `RESTRICT`。
3. **专家 `4ef4d93` §5.2 低优建议（3 项）**：
   - 补 `websocket_authenticate` 拦 `pwd_must_change`、`change_password` 5 错锁、扩展节点软删同名 409 三处单测，及 `LoginService.refresh_token` `user.status == 1` 补 `USER_DISABLED` 与清退会话；
   - `platform-web` 解绑微信正则统一 `min_length=2`、`mp-app` `chooseImage` 降级分支补 `10MB` 拦截、同步产品账密登录 `pc` 7 天会话口径、后续对齐 `RULE-01 v1.2` 企业审计委托与 `revoke_admin` `EX-04` 踢会话；
   - `tenant/project/model.py` 第 80 行列注释 `(01~12)` 改为 `(01~11)`。
4. **跨仓产品协同**：跟进协同仓 `00-prd-v3.0-master.md` 第二段正文及双端交互原型送审与 `reviews/00-prd-v3.0-master/` 首轮评审。
5. **跟进专家复核** `62d371d` 归档落盘结果（协同仓 `STATUS.md` §4 对应行），复核通过后将该行状态更新为已闭环。

## 4. 本机 / 运行环境注意事项

- 未获当次明确授权禁止对真实库执行 `scripts/reset_test_data.py --execute`；本机工程仓存在 4 个未跟踪前端 `.env*` 文件勿触碰提交，环境边界见 [`docs/development-environment-setup.md`](../development-environment-setup.md)。
- 严守目录隔离：`docs/06-collaboration/` 已冻结、`docs/99-session-handoff/expert/` 不读不改、协同仓 `reference-materials/` 默认不扫原件。
