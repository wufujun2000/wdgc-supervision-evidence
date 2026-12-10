---
name: tech-self-review
description: 工程代码仓提审与合入前只读五维自审。先运行确定性门禁脚本，再从架构基线、迁移并发、权限安全、双轨前端与测试实证五个维度出具合规报告并只追加落盘至 docs/05-verification/internal-reviews/。
---

# 技术团队提审前五维只读自审（Tech Self-Review）

本 Skill 用于在**向第三方专家送审或合入 `main` 前**，用干净独立的只读视角对工程仓变更进行系统把关。**内部自审报告仅用于技术侧自查收口，绝不能替代 `docs/01-review-reports/` 的第三方专家独立评审。**

---

## 1. 硬前提与隔离红线（违反即停止）

1. **必须在干净会话执行**：若当前会话刚刚执行过大量改码或修 Bug，请提醒开发者**新开一条干净会话**后再调用本 Skill，切断“顺着原思路替自己圆话”的上下文偏见。
2. **禁止读取的目录**：
   - 严禁读取 `docs/99-session-handoff/expert/`；
   - 严禁扫描 `.rgignore` 屏蔽的 4 个历史归档目录（`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/_archive/`、`docs/04-baseline-data/_archive/`）；
   - 严禁主动扫描协同仓 `reference-materials/` 与 `reviews/*/_archive/`；
   - 不轻信 `docs/99-session-handoff/tech/CURRENT.md` 或 commit message 中的“已通过”自评，所有结论必须来自本次真实 `git diff`、源码与实跑输出。
3. **严格只读与唯一白名单写入**：
   - **唯一允许写入路径**：只追加新建 `docs/05-verification/internal-reviews/TR-YYYYMMDD-<主题>.md`（同日复审加 `-2`、`-3`；**严禁覆盖或删改历史自审报告**）；
   - **全仓其余零写入**：严禁修改任何源码、迁移脚本、测试代码、配置文件、`docs/01-review-reports/`、`docs/99-session-handoff/` 或协同仓任何文件；
   - **禁止副作用命令**：严禁运行 `git add`/`commit`/`push`/`checkout`/`reset`、严禁运行 `ruff --fix` / `eslint --fix`、未获明确授权严禁运行任何数据库写操作（`--execute` / `alembic upgrade`）。

---

## 2. 标准执行流程（Step 1 ~ Step 3）

### Step 1：确定性硬门禁先行（零跳过）

先运行仓库只读门禁脚本（指定待审基线分支或提交，默认相对 `main` 或当前工作区）：

```bash
python3 scripts/tech_self_check.py --base <基线分支或commit，如 main>
```

- 将脚本的**完整命令、退出码与 5 项检查原始摘要**原样记录到报告中；
- **硬阻断规则**：只要任意一项硬门禁返回 `FAIL`（退出码非 `0`），必须在报告中直接给出 **`TR-P0-01`（阻断送审）** 与 **`Needs Rework`** 裁定。

### Step 2：五维只读深度自审（动态对齐权威真值）

先动态读取协同仓现行最高口径（`../wdgc-supervision-evidence-collab/baseline/decisions/` 全部现行决议、`baseline/domain-rules/`、`STATUS.md`）及工程仓 `docs/03-architecture/`、`docs/07-contracts/`，结合真实 `git diff` 逐维核查：

1. **维度 1 · 基线与架构对齐**：
   - 变更是否与 `baseline/decisions/`、`baseline/domain-rules/` 及 `docs/03-architecture/` 一致，无偏离一期业务边界；
   - 若涉及字段/字典/命名/留存规则，是否只改 `src/backend/evidence_contract/` 并通过生成器同步 `docs/07-contracts/prd-v3-ch6-evidence-contract.md`（未手改生成物）；
   - 是否未触碰上游参照 `vendor/`。
2. **维度 2 · 数据模型、迁移与事务并发**：
   - Alembic 是否保持单头链，`upgrade` 与 `downgrade` 是否对称、外键 `ondelete`（如 `RESTRICT`）与唯一约束是否合理；
   - 核心写操作（提交、销项、状态切换、基线锁版/换锁）是否具备事务原子性、条件乐观锁或并发幂等保护；
   - 测试脚本与初始化脚本是否严守双环境隔离红线，无混连生产库风险。
3. **维度 3 · 身份权限域隔离与安全红线**：
   - 平台域（`sys_user` / 平台角色菜单）与租户域（`biz_tenant_member` / `biz_project_member`）是否双向隔离，无端权混淆或越权访问；
   - 上传校验是否强校验 MIME/魔数、文件后缀与体积限额，脱敏输出是否生效；
   - 无硬编码密钥/Token/真实 `.env` 入库风险，异常响应与空态不泄露内网或敏感库名。
4. **维度 4 · 双轨前端与原型消费边界**：
   - **轨道 A（`src/platform-web/`）**：仅限平台运营治理域，严格使用 Vue 3 + Element Plus，未混入租户业务页面或 Ant Design；
   - **轨道 B（`src/mp-app/`、`src/tenant-web/`）**：是否正确通过 `adapter.ts` 防腐适配层解耦原型结构、严禁将生产代码或 `adapter.ts` 回传协同仓；UI 组件库不跨端混用；`src/mp-app/` 新增/改动页面是否坚持标准 Flex/SCSS，**未新增 UnoCSS 类名**。
5. **维度 5 · 测试实证与可交付洁净度**：
   - 新增或修改的核心逻辑、权限边界、异常分支是否均有针对性自动化测试；
   - **实证铁律**：明确区分**“本次会话实际运行并观察到输出通过的命令”**与**“本次未实跑项”**（如需真实 MySQL、微信开发者工具或真机环境的用例），**未经亲手实跑通过严禁写成“已通过”**；
   - 核查无遗留调试日志、死代码、未登记的 P1/P2 尾项或误混入临时文件。

### Step 3：只追加写入自审报告

写入 `docs/05-verification/internal-reviews/TR-YYYYMMDD-<主题>.md`，必须包含以下结构：

````markdown
# 提审前技术自审报告（TR-YYYYMMDD-<主题>）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支/提交 `<git rev-parse --short HEAD>`（对比基线 `<base>`）｜**协同仓基线水位**：`<collab HEAD>`

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review` / `Ready with Minor Comments` / `Needs Rework`
- **确定性门禁脚本（`python3 scripts/tech_self_check.py`）**：退出码 `<0|1>`

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS / FAIL | ... |
| B6 契约 `--check` | PASS / FAIL | ... |
| Ruff 增量只读检查 | PASS / FAIL | ... |
| `vendor/` 零改动 | PASS / FAIL | ... |
| 敏感文件与禁改区 | PASS / WARN / FAIL | ... |

## 2. 分级问题清单（无问题则写“无”）

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。

### [TR-P0-01] <问题标题>
- **位置与实证**：`<精确文件路径:行号>`（附对应代码/输出证据）
- **违反口径**：<对齐的 baseline/ADR/红线条款>
- **最小修复建议**：<可执行的修改方向>

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 / 有问题 | ... |
| 2. 模型、迁移与并发 | 通过 / 有问题 | ... |
| 3. 权限域隔离与安全 | 通过 / 有问题 | ... |
| 4. 双轨前端与原型边界 | 通过 / 有问题 / 不涉及 | ... |
| 5. 测试实证与洁净度 | 通过 / 有问题 | ... |

## 4. 本次实跑验证与未覆盖声明

- **本次亲自实跑命令与结果**（必须贴真实命令与退出码/用例计数）：
  - `...`
- **本次未实跑 / 未覆盖范围**（如未连真实 MySQL 3307、未跑微信真机、仅静态阅读等，如实列出）：
  - `...`
````
