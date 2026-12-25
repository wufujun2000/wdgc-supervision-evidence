# 提审前技术自审报告（TR-20261225-t0032-b3a-evidence-core-remediation-2）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：最终返修提交 `e32e1b7`（`e32e1b7ca4304dd35b267a2a9febbe2cb4cee651`，父提交 `d6d514e`；增量范围 `d6d514e..e32e1b7`，1 个文件 `+1 / -1`；分支 `feature/T-0032-b3a-evidence-core`，合并基点 `fec5f67`，领先 `origin/main@d13d83b` 共 3 个提交）｜门禁脚本解析到的基线 `origin/main@d13d83b`｜**协同仓基线水位**：本轮未刷新（任务边界禁止访问协同仓，如实标注，不作任何核验声明）

> - **报告性质**：对 T-0032 最终返修的增量独立内审。前次报告 `TR-20261225-t0032-b3a-evidence-core-remediation.md` 已对 `26af94d..d6d514e` 做完整复审并裁定 `Ready for Expert Review`；本报告只核对其后的增量 `d6d514e..e32e1b7` 与最终工作树边界，并据此判断最终 `HEAD` 是否维持该裁定。
> - **前次报告保持原样**：本轮未改写前次报告，其 `sha256` 为 `3bdb65106a73347e382ee9813fea53a2ffcb4611317e24077f736d51acb50f29`（17085 字节，修改时间 `2026-12-25 10:15:03 +0800`），本轮写入前后一致。
> - **审查者立场**：未参与编码的独立只读内审会话；未修改任何源码、迁移、测试、配置或协同仓文件，仅新建本报告，未执行 `git add`/`commit`/`push`。
> - **实证归属**：第 4 节把"本轮亲自实跑""smol 提供""主代理提供"三类证据分列；未经本轮亲手运行的测试一律不写"已通过"。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready for Expert Review`（维持前次报告裁定）
- **裁定理由**：本轮亲自实跑确定性门禁退出码 `0`，5 项检查无 `FAIL`（1 项 `WARN` 为工作区既有未跟踪环境文件提醒，两个返修提交均未包含）。增量 `d6d514e..e32e1b7` 只删除了 `seal` 篡改阻断提示中的"并记录安全审计"，前次 `TR-P3-01` 指出的与实现不符的承诺已消失；该分支的触发条件、`409` 状态码与 `EX-15` 错误码一字未改，抛错之前的全部语句也不变。文案在 `src/` 内没有任何测试或前端引用。前次 `TR-P3-02` 所述的闸门次序维持原状，符合专家 `E-P1-01` 的字面要求，本轮不扩大修复范围。两个返修提交未夹带 `.env*` 或其他改动。文案修改后的用例运行结果来自 smol 实证，本轮未实跑 `pytest`，边界见第 4 节。

- **确定性门禁脚本**：命令 `python3 scripts/tech_self_check.py --base origin/main`，退出码 `0`

| 检查项 | 状态 | 本轮实跑摘要（原样摘录，仓根目录以 `<本仓路径>` 代替） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: a9b0c1d2e3f4 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: <本仓路径>/docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 38 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development` |

门禁脚本首行输出 `[tech_self_check] repo=<本仓路径> base=origin/main changed=51`，末行 `[tech_self_check] result=PASS (exit=0)`。

- **`changed=51` 的构成**：脚本 `collect_changed_paths`（`scripts/tech_self_check.py:89-130`）把"相对基线的已提交变更"与"工作区未跟踪文件"合并去重。本轮 `git diff --name-only fec5f67 HEAD` 为 46 个文件（合并基点到 `HEAD`，与 `origin/main...HEAD` 相同），`git ls-files --others --exclude-standard` 为 5 个文件，合计 51。前次报告记录的 `50` 与本轮相差的 1 个文件就是前次报告自身，它现在是工作区的未跟踪文件。Ruff 增量检查的对象仍是 38 个变更 Python 文件，与前次一致。
- **`WARN` 说明**：3 个提醒均为用户既有未跟踪环境文件；第 4 个未跟踪环境文件 `src/platform-web/.env` 在脚本白名单内，故未列出。已跟踪的环境文件只有 3 个 `.example` 模板。

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **P0**：无。
- **P1**：无。
- **P2**：无。
- **P3 备注**：前次报告的 2 项备注状态如下，均不阻断送审。

### [TR-P3-01]（已关闭）`seal` 的 `tampered` 阻断提示承诺"记录安全审计"，而该分支自身不写审计

- **处置核验**：增量提交 `e32e1b7` 采用了前次报告给出的第二种最小修复，即修改提示、不再承诺审计。`src/backend/app/modules/mp/evidence/media_service.py:755` 现文案为"检测到该证据文件完整性校验异常（哈希不一致），系统已阻断提交固化，请联系技术支持核查原始存储。"，"并记录安全审计"已删除。
- **同文件其余承诺核对**：文件中仍保留两处"并记录安全审计"，位于 `:929`（预览）和 `:1016`（哈希核验）。两处在抛错前都先写审计（`:913-926`、`:998-1012`）再提交（`:927`、`:1014`），与文案相符。这两处不在本次增量内，无需处理。
- **结论**：前次 `TR-P3-01` 关闭。固化被阻断的这一次尝试本身仍不写审计，这一事实没有变化，但对外提示已不再作出与实现不符的陈述。是否为 `seal` 阻断补充审计留痕，仍由专家裁定，不属于本轮必改项。

### [TR-P3-02]（维持，不作为缺陷）节点与项目写状态校验先于幂等返回

- **现状核验**：`seal_media` 的次序没有变化，依次为 `:745` 节点状态校验、`:747-748` 创建人校验、`:749-750` 项目在监校验、`:751-752` 已固化原样返回、`:753-758` 篡改阻断。`create_draft` 的 `:486` 同样位于"上传会话已关联则原样返回"分支之前。
- **影响**：创建人在媒体已固化、且节点随后变为闭环状态或进入整改（提交人非本人）之后重试固化，会得到 `409` 或 `403` 而不是 `200`。这只在响应丢失后重试且节点状态恰好已变更时出现，不涉及数据风险。
- **不扩大修复范围的理由**：专家 `E-P1-01` 的最小修复方案与复验标准（`origin/main` 上的专家报告第 71-72 行）只要求"已闭环节点挂草稿/固化返 `409`"和"`pending_rectify` 节点跨 `SA` 返 `403 NODE_DUTY_ROLE_FORBIDDEN`"，没有要求节点闭环后的重试幂等返回 `200`。如果把节点校验移到幂等返回之后，已固化媒体在已闭环节点上固化会返回 `200`，反而偏离复验标准的字面要求。因此本轮维持现状。

### 2.1 增量核验（`d6d514e..e32e1b7`）

| 核验项 | 结论 | 本轮实证 |
| :--- | :---: | :--- |
| 增量范围 | 通过 | `git diff --stat d6d514e..e32e1b7` 为 `media_service.py` 1 个文件 `+1 / -1`；`git diff-tree -r --name-status d6d514e e32e1b7` 仅该文件为 `M`；`e32e1b7` 为单父提交，父提交是 `d6d514e`；`git rev-list --count d6d514e..HEAD` 为 `1` |
| 提示文案的字节级比对 | 通过 | 本轮用只读脚本经 `git show <修订>:<路径>` 取出两个修订的文件内容进行比对：总行数相同（1054），除目标行外逐行一致；旧文案去掉"并记录安全审计"后与新文案逐字相等，前后缀不变；新行是 NFC 编码，没有行尾空白和制表符 |
| `409 EX-15` 语义不变 | 通过 | 差异只涉及 `:755` 的字符串。`:753` 的触发条件、`:756` 的 `RET.CONFLICT`（`common/enums.py:163`，对应 `409`）和 `:757` 的 `error_codes.EVIDENCE_INTEGRITY_MISMATCH`（`common/error_codes.py:42`，值为 `EX-15`）均未改动。本轮阅读 `:713-758`，未见写语句；`seal_media` 从 `:713` 到 `:758` 之间没有 `commit()`，下一个 `commit()` 在 `:830` |
| 回归用例与文案解耦 | 通过 | `src/backend/tests/test_t0032_evidence_media.py:1841-1854` 断言 `409`、`error_code == "EX-15"`、`data is None` 以及媒体状态不变，不断言 `msg`；该文件对 `body["msg"]` 的唯一断言在 `:1987`，针对预览上游错误，与此无关 |
| 提示文案的消费方 | 无受影响方 | 该字符串经 `_error`（`:106-107`）进入 `CustomException.msg`，由全局处理器 `core/exceptions.py:184` 原样输出为响应的 `msg` 字段；`core/exceptions.py:132` 的注释写明前端分支依据是 `error_code`，不随文案变化。在 `src/`、`docs/05-verification/`、`docs/03-architecture/`、`docs/07-contracts/` 内检索"记录安全审计"，源码只命中上述 `:929`、`:1016` 两处属实文案；在 `docs/99-session-handoff/tech/` 与 `docs/01-review-reports/` 非归档部分检索，零命中 |
| 前次报告引用的行号 | 仍然有效 | 两个修订行数相同，只有目标行的内容不同，前次报告引用的行号不会偏移。本轮抽核 `:292`、`:486`、`:745-758`、`:912-932`、`:995-1018`，与前次报告的描述一致 |
| 未夹带 `.env*` 或其他改动 | 通过 | `git diff --name-only 26af94d HEAD` 对 `.env`、`.pem`、`.key`、`id_rsa`、`credential`、`secret` 零命中；暂存区为空，已跟踪文件没有改动；`git stash list` 为 0；只有 1 个工作树。工作区的未跟踪文件共 5 个：前次报告和 4 个本地环境文件（`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env`、`src/platform-web/.env.development`）。加上本报告后为 6 个 |

## 3. 五维审查结论摘要

本节只针对增量 `d6d514e..e32e1b7`；`26af94d..d6d514e` 的五维结论以前次报告为准。

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 增量只有 1 个后端源码文件中的 1 处用户提示；`evidence_contract/`、`docs/07-contracts/`、`vendor/` 未被触碰，B6 生成物一致 |
| 2. 模型、迁移与并发 | 通过 | 没有迁移、模型、事务或并发逻辑的改动；Alembic 仍是单头 `a9b0c1d2e3f4` |
| 3. 权限域隔离与安全 | 通过 | 创建人校验（`:747-748`）与节点状态校验（`:745`）的位置未变；`409 EX-15` 的阻断语义未变；没有密钥或 `.env*` 文件进入提交 |
| 4. 双轨前端与原型边界 | 不涉及 | 增量没有前端文件改动 |
| 5. 测试实证与洁净度 | 通过 | 提示文案与测试用例互不依赖；门禁的 Ruff 增量检查通过；工作区没有已跟踪文件的改动，也没有暂存内容或调试代码。用例运行证据见第 4 节，本轮未实跑 |

## 4. 本次实跑验证与未覆盖声明

### 4.1 本轮亲自实跑

- `python3 scripts/tech_self_check.py --base origin/main`：退出码 `0`，5 项摘要见第 1 节。
- 提交与差异核对：`git log --oneline -8`、`git rev-parse HEAD`、`git log --format='%H %an %ad %s' --date=iso d6d514e..e32e1b7`、`git show --stat --format=... e32e1b7`、`git show --format= e32e1b7`、`git diff --stat d6d514e..e32e1b7`、`git diff d6d514e..e32e1b7`、`git diff-tree -r --name-status d6d514e e32e1b7`、`git rev-list --count d6d514e..HEAD`。
- 工作树边界核对：`git status --short`、`git status --short --untracked-files=no`、`git status --short --ignored`（只筛与环境相关的条目）、`git diff --stat HEAD`、`git diff --cached --stat`、`git ls-files`（筛 `.env`）、`git ls-files --others --exclude-standard`、`git stash list`、`git worktree list`、`git merge-base HEAD origin/main`、`git log --oneline origin/main..HEAD`。
- 用只读 Python 脚本比对两个修订的文件内容，结果见 2.1。
- `rg` 检索"记录安全审计"、"完整性校验异常"、"检测到该证据文件"和 `EVIDENCE_INTEGRITY_MISMATCH`，范围见 2.1。
- 阅读以下代码：`media_service.py` 的 `:106-114`、`:478-499`、`:713-773`、`:904-1022`；`test_t0032_evidence_media.py:1835-1863`；`core/exceptions.py` 的全局处理器输出；`scripts/tech_self_check.py:88-151`。
- 用 `git show origin/main:docs/01-review-reports/E-review-t0032-b3a-evidence-core-2026-12-25.md` 检索 `E-P1-01` 条目（第 66-72 行），核对专家对节点状态校验的要求原文。

### 4.2 smol 提供（非本轮实跑，未经本轮复现）

- 提示文案修改后，实跑 `test_seal_tampered_draft_returns_ex15_without_state_change`，结果为 `1 passed, 31 deselected`；该文件的 Ruff 检查结果为 `All checks passed`。

### 4.3 主代理提供（非本轮实跑，未经本轮复现）

- 返修提交 `d6d514e` 时，六个受影响的测试文件共 `98 passed`。这次运行早于提示文案的修改。
- MySQL `8.0.46` 上 `json_valid` 的实证见前次报告第 5.3 节（smol 提供）。

### 4.4 本轮未实跑 / 未覆盖范围

- 本轮没有运行 `pytest`，因为任务边界禁止数据库写操作，而该用例会经 `async_db_session()` 写库。主代理与 smol 提供的证据显示，提示文案修改后只重跑了 2.1 提到的这 1 个用例，其余用例没有在 `e32e1b7` 上重跑。本轮判断其余用例不受影响的依据是该文案在 `src/` 内没有任何测试或前端引用，这属于静态推断，不是实跑结果。
- 本轮没有连接真实 MySQL，也没有验证真实 S3/ROS 端到端链路、微信开发者工具和真机。
- 前次报告第 3 节的回归专项（事务提交边界、孤儿清理竞争等）本轮没有重跑，也没有重新核验。增量没有改动相关代码，除目标行外逐行一致，因此沿用前次报告的结论。
- 协同仓基线水位没有刷新；分支与 `origin/main@d13d83b` 的合并没有实际演练。
- 是否为 `seal` 阻断补充审计留痕属于产品和专家的取舍。本轮只确认了提示文案与实现一致，没有评估补充审计的必要性。
