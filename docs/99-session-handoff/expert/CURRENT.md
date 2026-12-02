# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-03（工程仓 `main` 基于 `6b7c60d` 落盘本轮专项单 ／ 协同仓 `main` `51daf2f`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`6b7c60d`（及紧随本轮专项评审单提交）
  - `2a6fb39`＋`076c4f7`：第一段身份闭环＋D1/B1/B6 及双环境隔离已合入 `main`。
  - **2026-12-03 新增专项评审单**：[`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](../01-review-reports/E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)（按 `DEC-005` 拆分阶段一开源底座封窗安全加固 `S-01~S-05` / 权限与节点库 Bug 修复 `B-01~B-05` / 前端断点 `F-01~F-02`，与阶段二 `DEC-005` 结构就绪及 `evidence_contract` 瘦身重构）。
- **协同仓 `main`**：`51daf2f`
  - **2026-12-03 最高准绳定调**：已落盘 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)（项目负责人拍板：一期仅做小程序按节点履职留痕、不做审批流/独立隐患模块/五方签认/工地监控/设备编号入库、纸质单据相机翻拍、节点角色门槛 `min_duty_role` 向下兼容、`SZ/SP/SA` 现场选加节点、工号与项目编号自动生成＋非必填备案号＋三方不越位与 6 大对象总账），并已完成 [`RULE-04`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/04-现场采集技术指引、法定履约单据与出证口径.md) 纠偏。
  - **PRD 第一段 `r2`**：[`r2-20261202-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r2-20261202-expert.md)（`E-06~E-12`）与增补件 [`r2-20261203-expert-2.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r2-20261203-expert-2.md)（`E-13~E-18` ＋ 第二段 `DEC-005` 减负指引）已发送，看板 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md) 已刷新。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`工程仓 AGENTS.md`](../../AGENTS.md) ＋ [`协同仓 AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)（严禁主动扫描 `reference-materials/` 二进制原件、`_archive/`、冻结目录 `docs/06-collaboration/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径**：[`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)（冲突时覆盖既有旧细则与 v1 `RULE-03`）
3. 协同仓看板与历史基线：[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)、`DEC-001`~`DEC-004`、`RULE-01`~`RULE-04`
4. PRD 第一段待审/回应池：[`r2-20261202-expert.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r2-20261202-expert.md)、[`r2-20261203-expert-2.md`](../../../wdgc-supervision-evidence-collab/reviews/01-tenant-identity-auth/r2-20261203-expert-2.md)
5. 工程仓当前专项整改单：[`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](../01-review-reports/E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)

## 3. 当前高优未闭环待办（3 条）

1. **跟踪产品 PRD 第一段 `r2` 合并收口与第二段起草**：产品提交 `r2-YYYYMMDD-product.md` 合并回应 `E-06~E-18` 后，执行专家＋技术联合复核闭环第一段；同时把关产品按 `DEC-005` 起草 PRD 第二段与双端原型（第 6 章须待新版 `RULE-03` 覆盖后嵌入）。
2. **复验技术“阶段一底座封窗加固”交付**：重点实证核验 `S-01~S-05` 安全洞封堵、`B-01~B-05` 租户列表权限与冻结清会话修复、及 `platform-web`/`mp-app` 联调断裂清理（`F-01~F-02`）。
3. **复验技术“阶段二 `DEC-005` 结构就绪与 `evidence_contract` 重建”交付**：核验 `min_duty_role` 与项目节点任务设计、`evidence_contract/` 删除 `monitor_raw` 并修复 8 处硬伤、`generate_prd_ch6_contract.py --check` 零漂移后批准覆写协同仓新版 `RULE-03` 只读副本。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase`（工程仓工作区保留既有的未跟踪 `.workbuddy-ai/`，提交时严禁 `git add .` 混入该目录）。
- 本机无 Docker 且默认 Python 缺 `fastapi`/`alembic`：可本地实跑 `evidence_contract` 纯 Python 测试与 `--check` 脚本；需要 MySQL 8.0 / FastAPI / Redis 的测试标注“技术侧自报（待 CI / 真实环境复验）”。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；评审结论按本轮定调坚持“抓大放小、实证精准、三层跨检”。
