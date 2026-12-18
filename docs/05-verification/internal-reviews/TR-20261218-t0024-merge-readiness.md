# 提审前技术自审报告（TR-20261218-t0024-merge-readiness）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。本报告只回答"T-0024 已获专家批复验的提交能否合入 `main`、合入路径是否合理、关单前还差什么"，不改变专家裁定。
> **审查基准**：分支 `feat/t0018-double-layer-upload`（本地分支名，跟踪 `origin/feat/t0018-double-layer-upload-recheck`），提交 `e2557fd`（完整 `e2557fdca035515860d05e15096c4d1c6201aec2`，对比基线 `origin/main` = `9950e4d`，完整 `9950e4d9776d23e9ea88ffc55b2c1abf0f3e3a46`）｜**协同仓基线水位**：`e5b7469`（完整 `e5b746943ef09c236c1a3e24323d1bbc6039a316`）
> **复核性质**：T-0024 合入 `main` 前独立 slow 只读自审（全新会话，审查者未参与编码）。全程只读：未修改任何源码、测试、配置、协同仓文件；未执行 `git add` / `commit` / `push` / `checkout` / `merge` / `fetch`；未写入飞书看板（仅 `apptablefield_list` 与 `apptablerecord_search` 两个只读查询）；未连接真实 MySQL / Redis / 雨云 ROS。未读取 `docs/99-session-handoff/expert/`（仅在 `git diff --name-status` 输出中见到其文件路径）、`.rgignore` 屏蔽的 4 个历史归档目录、协同仓 `reference-materials/` 与 `reviews/*/_archive/`，未读取工作区 4 个未跟踪 `.env*` 的内容。本报告为本次唯一写入（新建，未覆盖任何历史报告）。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready with Minor Comments`
- **裁定理由**：
  1. 确定性硬门禁全部通过（4 PASS + 1 WARN，退出码 `0`），WARN 仅为既有本机未跟踪 `.env*` 提醒，与待合入内容无关。
  2. 待合入提交 `e2557fd` 与专家快速复验放行的提交为**同一提交**（本地 `HEAD`、`origin/feat/t0018-double-layer-upload-recheck`、远端 `refs/heads/feat/t0018-double-layer-upload-recheck` 三者一致），生产代码树即专家批准树，未发生任何改写。
  3. 专家必清的 5 项返修（`B-01`~`B-03`、`P1-01`、`P1-03`）经源码锚点复核与本次实跑均保持关闭，未回潮；本次未发现 `P0` / `P1` / `P2` 级问题，仅有 4 项 `P3` 备注（§2）。
  4. `origin/main` 在专家复验之后又前进了 1 个提交（专家自己的 `9950e4d`），快进合入已不可行；因两侧变更文件零重叠，**保留获批提交做非快进合并**是合理路径（§1.1）。
  5. 本裁定只覆盖"可合入"。**T-0024 关单另受 Zero-Drop 门禁约束**：专家列出的 5 项延后事项（`P1-02` ＋ `P2-01`~`P2-04`）截至本次核验仍未完整挂载，挂载完成前不得关闭 T-0024（§3）。
- **确定性门禁脚本（完整命令：`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要（原样记录） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: e7f8a9b0c1d2 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 13 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`；三项为 `src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`（另有白名单内的 `src/platform-web/.env` 同为未跟踪）。均为本机环境配置，不属于待合入内容，本次未读取其内容。 |

门禁首行与末行原始输出：`[tech_self_check] repo=<工程仓路径> base=origin/main changed=37`、`[tech_self_check] result=PASS (exit=0)`（耗时 1.23s；`changed=37` = 33 个已提交变更文件 + 4 个未跟踪 `.env*`）。

### 1.1 合入路径核验（`origin/main...HEAD` 真实 diff）

| 核验项 | 结论 | 实证 |
| :--- | :---: | :--- |
| 待合入提交即专家批准提交 | 通过 | 本地 `HEAD` = `e2557fdca…`；`git rev-parse origin/feat/t0018-double-layer-upload-recheck` = `e2557fdca…`；只读 `git ls-remote origin` 显示 `refs/heads/feat/t0018-double-layer-upload-recheck` = `e2557fdca…`、`refs/heads/main` = `9950e4d9…`（与本地 `origin/main` 一致）。专家复验报告"复验对象"为 `e2557fdca…`，三者相同，因此被合入的生产代码树就是专家批准的树。 |
| 被测代码与提交一致 | 通过 | 审查前、两次测试后 `git status --short` 均只有上述 4 个未跟踪 `.env*`，已跟踪文件零修改。 |
| 待合入范围 | 通过 | `git log --oneline origin/main..HEAD` 共 5 个提交：`8fd4e3b`（实现双层分片上传）、`dddbc8d`（修复 HTTP 提交竞态）、`f1a7f86`（加固上传恢复与私有聚合）、`7d5e75f`（记录真实 ROS 联调证据）、`e2557fd`（修复 T-0024 复核问题）。`git diff --stat origin/main...HEAD` = 33 个文件、`+4503 / -67`；`git diff --check` 退出码 `0`。其中后端生产代码 11 个文件、后端测试 2 个、移动端 9 个（含 2 个测试与锁文件）、文档与验证报告 11 个。 |
| 禁改区零触碰 | 通过 | `git diff --stat origin/main...HEAD -- 'src/mp-app/*.vue' src/platform-web src/tenant-web vendor src/backend/evidence_contract docs/07-contracts` 输出为空；新增行密钥特征扫描（`AKIA…`、`LTAI…`、私钥块、`app_secret` 等）0 命中。 |
| `main` 相对分叉点新增内容 | 已核清 | 分叉点 `c108e98`。`git log HEAD..origin/main` 仅 1 个提交 `9950e4d`（专家）。`git diff --name-status HEAD...origin/main` 为两处：`A docs/01-review-reports/E-review-t0018-double-layer-upload-recheck-2026-12-18.md`、`M docs/99-session-handoff/expert/CURRENT.md`。即 `main` 新增的是"专家复验报告 + 专家交接指针更新"，全部位于专家域。需要说明的是，"main 仅新增专家报告"的表述不够精确：该提交同时更新了专家 handoff 指针文件（本自审只看到路径，未读取内容）。 |
| 冲突面 | 无重叠 | 以分叉点 `c108e98` 为基准，分别取 `main` 侧与 `HEAD` 侧的变更文件集合求交集，结果为空。[INFERENCE] 据此两侧不存在同文件改动，合并应无冲突；受只读约束，本次未实际执行 `git merge`，最终以执行合并时的输出为准。 |
| 快进合入可行性 | 已不可行 | `git merge-base --is-ancestor origin/main HEAD` 返回否：`9950e4d` 不是 `e2557fd` 的祖先。专家复验报告中的 `FF_MERGE_OK` 以 `origin/main @ c108e98` 为前提，该前提已被其后的 `9950e4d` 改变。 |
| 合入路径 | 保留获批提交，非快进合并 | 两种可行做法：(a) 把 `e2557fd` rebase 或 cherry-pick 到最新 `main`，会产生新的提交号，使专家报告、协同仓 `STATUS.md` 与看板中登记的批准锚点 `e2557fd` 失效，等于让未经复验的新提交进入 `main`；(b) 在 `main` 上以合并提交并入 `e2557fd`，获批提交原样成为第二父提交，其内容与提交号都不变，合并结果相对 `e2557fd` 只多出 `main` 侧的 2 个专家文件，相对 `9950e4d` 则恰为已批准的 33 个文件，且技术侧没有改动任何专家域文件。因此 (b) 是合理路径，不应改写获批提交。 |

### 1.2 专家五项必清返修复核（源码锚点 + 本次实跑）

| 编号 | 结论 | 核验锚点与实证（`@ e2557fd`） |
| :--- | :---: | :--- |
| `B-01` 日志流式冲突与内存绕过 | 保持关闭 | `src/backend/app/core/router_class.py`：`application/octet-stream` 与已消费流只记元数据（`:191-202`）；未消费、无缓存的非表单请求在 `Content-Length` 超过 64KiB 时直接记 `omitted`（`:214-222`），否则经 `_read_bounded_request_body` 最多读取 64KiB+1 字节并在 `finally` 关闭流（`:66-81`、`:223-228`）；全文件已无对未消费流的无界 `request.body()`。本次实跑 `test_five_routes_success_envelope_and_raw_body`、`test_streaming_put_logs_safe_metadata_without_body_read_or_warning`、`test_modified_content_type_duplicate_put_big_body_skips_log_read_and_raw_body` → `3 passed, 22 deselected in 10.82s`，输出中 `操作日志采集异常` 0 次、`Stream consumed` 0 次。 |
| `B-02` `complete()` 超时与 `409` 契约 | 保持关闭 | 移动端：`src/mp-app/src/api/module_evidence/index.ts:5,67` 显式 `EVIDENCE_COMPLETE_TIMEOUT_MS = 15 * 60 * 1000`，与后端 `REMOTE_UPLOAD_LEASE`（`service.py:38`）一致；`src/mp-app/src/http/adapters/alova.ts:126-128` 支持按请求覆盖 `timeout`，`:214` 在抛出的错误上带 `statusCode`，供 `evidenceUpload.ts:227-230` 的 `httpStatus` 读取；`evidenceUpload.ts:256-275` 的 `completeOnceWithRefresh` 经 `control.send` 发起，`complete` 仅在 `:419`、`:443` 两处调用，非 `409` 的 `4xx` 直接失败，`409` / 网络 / 超时 / `5xx` 一律先 `GET` 刷新。后端：`service.py:567` 远端固化失败返回 `RET.BAD_GATEWAY`，HTTP 用例断言 `502 → failed → done`。本轮未重跑移动端测试（见 §5）。 |
| `B-03` 移除 `Promise.withResolvers` | 保持关闭 | `evidenceUpload.ts:142-156`、`:459-463` 均为标准 `new Promise(...)`；本次实跑 `grep -rn "withResolvers" src/mp-app/src` 0 命中。 |
| `P1-01` 项目生命周期写门禁 | 保持关闭 | `service.py:97-102` 仅在 `require_writable` 时要求 `ProjectStatus.IN_SUPERVISION`，否则 `409` + `PROJECT_WRITE_FORBIDDEN_IN_STATUS`；`create` / `put_chunk` / `complete` 分别在 `:316`、`:383`、`:446` 传入 `require_writable=True`；`get`（`:364`）与 `abort`（`:433`）保持可读可终止。本次实跑 `test_non_in_supervision_project_blocks_create_put_complete`（3 种状态 × 3 个操作）、`test_non_in_supervision_project_allows_member_get_and_abort`、`test_http_non_in_supervision_project_returns_409_and_allows_get_abort` 均通过。 |
| `P1-03` JPEG 尾 64KB 窗口校验 | 保持关闭 | `service.py:195-200`：保留文件头 `b"\xff\xd8\xff"`，尾部在 `min(expected_size, 65536)` 窗口内查找 `b"\xff\xd9"`；PDF / MP4 校验未放宽。本次实跑 `test_jpeg_complete_validates_bounded_tail_window`（厂商追加字节、65534 字节入窗、65535 字节超窗、无 EOI 四例）通过。 |

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。
- **`TR-P0` / `TR-P1` / `TR-P2`：无。**

### [TR-P3-01] 未消费的表单请求仍走无上限的 `request.form()`（既有行为，本次未引入）
- **位置与实证**：`src/backend/app/core/router_class.py:208`。对已登记分片重复 `PUT` 且把 `Content-Type` 改为 `application/x-www-form-urlencoded` 时，服务层幂等早退不读流（`service.py:405-407`），日志器随后执行 `await request.form()`。已核对本次运行环境的 Starlette `0.52.1`：`FormParser.parse` 把全部字段数据累加进内存，没有大小上限。
- **影响**：需要已认证的项目成员刻意构造请求；同一行为在修复前对所有表单请求同样存在，属于操作日志器的既有薄弱点，不是 `B-01` 的分片场景。实际占用还受反向代理请求体上限约束。
- **最小修复建议**：后续在调用 `request.form()` 前沿用"`Content-Length` 超限跳过、否则有界读取"的判断，或约定日志器只复用框架已缓存的表单。

### [TR-P3-02] 有界读取的"多条消息下超限停止并关闭流"分支缺少自动化回归用例
- **位置与实证**：`src/backend/app/core/router_class.py:66-81`。现有用例只覆盖"`Content-Length` 超限直接跳过"；`TestClient` 把请求体作为单条 ASGI 消息投递，无法触发"读到 64KiB+1 即停止"的路径。
- **影响**：该分支目前只由前两轮内审的仓外探针验证过，后续有人改动循环或 `aclose()` 时现有测试不会失败。
- **最小修复建议**：补一个直接调用 ASGI 应用、逐条投递 `http.request` 的用例，断言拉取字节数不超过 64KiB + 单条消息大小且日志为 `omitted`。

### [TR-P3-03] 合入操作需避开分支指针与本地环境陷阱（非代码缺陷）
- **位置与实证**：`git ls-remote origin` 显示 `refs/heads/feat/t0018-double-layer-upload` 仍指向 `37ad3f3`（返修前的送审提交，专家裁定为 `Request Changes`），获批提交只在 `refs/heads/feat/t0018-double-layer-upload-recheck`；本地分支却叫 `feat/t0018-double-layer-upload`。本地 `main` 分支停在 `89dfedf`（落后 `origin/main` 2 个提交）。工作区有 4 个未被 `.gitignore` 忽略的未跟踪 `.env*`（`git check-ignore` 仅对 `src/platform-web/.env` 命中白名单规则）。
- **影响**：按本地分支同名的远端分支合入会把未获批的 `37ad3f3` 并入 `main`；在过期的本地 `main` 上合并会得到错误结果；`git add -A` 会把本机环境文件带进提交。
- **最小修复建议**：合入时以完整提交号 `e2557fdca035515860d05e15096c4d1c6201aec2`（或 `origin/feat/t0018-double-layer-upload-recheck`）为合并对象；先把本地 `main` 更新到 `9950e4d`；合并前后不要执行 `git add -A`，并确认暂存区不含 `.env*`。

### [TR-P3-04] 非在监项目的 `complete` 冲突在移动端被归一为"请恢复重试"
- **位置与实证**：`src/mp-app/src/utils/evidenceUpload.ts:256-275`、`:422-424`。项目转为非在监后，后端 `complete` 返回 `409`（`service.py:97-102`），客户端按约定先 `GET`；由于 `GET` 对成员仍放行且状态未变，客户端最终抛出"证据合并失败或会话不可用（uploading）：请恢复重试"，丢掉了后端"仅在监状态项目允许写入"的具体原因。同一场景下分片 `PUT` 的 `409` 会被当作分片冲突重试至 `maxRetries` 后才抛出。
- **影响**：仅影响提示文案与少量多余请求，数据与状态机正确，会话仍可在项目恢复在监后继续。
- **最小修复建议**：`complete` / `uploadChunk` 收到带 `error_code` 的 `409` 时直接抛出后端原因，不再按"冲突后刷新"处理。

## 3. Zero-Drop 关单门禁：5 项挂载要求

依据协同仓 `baseline/governance/task-board-protocol.md` 第 5 条与专家快速复验报告 §三、§五，T-0024 伴随 5 项延后事项，须逐条完成"并入未关闭卡 DoD / 新建预备卡 / 项目负责人显式放弃"三选一挂载并写入关单留痕。本次只读核验结果如下（看板数据来自 2026-12-18 的只读查询）：

| 编号 | 要求 | 工程侧现状（`@ e2557fd`） | 挂载现状 |
| :--- | :--- | :--- | :--- |
| `P1-02` | 物理 / 逻辑路径与 T-0018 `ADR-004` 双向锚定 | 物理键为纯 ASCII 的 `evidence/{tenant_id}/{project_id}/{session_uuid}{ext}`（`service.py:331`）。协同仓 `RULE-03` §6.3 `B304`（第 112 行）与 §6.4（第 138 行）仍写明"6 段相对对象键"；工程仓 `ADR-002`（第 81 行）未调整；`docs/03-architecture/` 尚无 `ADR-004`。 | **部分完成**：项目负责人已把选项 A 写入 T-0018 DoD 第 5 条与第 6 条第 ③ 点（落盘 ADR-004 并标注微调 `ADR-002` / `RULE-03`）。`ADR-004` 尚未落盘，T-0024 的关单留痕尚未回指 T-0018。 |
| `P2-01` | 临时文件与重认领兜底 | ① `_cleanup_expired` 只回收 `uploading` / `failed`（`service.py:294`），不再回访的 `remote_uploading` 会话没有回收任务；② `create()` 预分配临时文件后 `flush()`（`:359`）失败时没有 `_unlink(temp_path)` 兜底；③ 租约过期重认领时跳过 `_validate_complete_file`（`:475`），复用本地临时文件前未复核 SHA256。 | **未挂载** |
| `P2-02` | 本地路径迁移冲突容错 | `evidenceUpload.ts:312` 在 `persisted.filePath !== options.filePath` 时直接抛错且不清除本地会话记录，文件迁入持久化沙箱后同一文件无法继续上传。 | **未挂载** |
| `P2-03` | 存储源与上限同源 | `create()` 调用 `get_active_source()` 未限定证据默认存储源（`service.py:325`）；`schema.py:16` 的上限写死为 `50 * 1024 * 1024`，未引用 `settings.EVIDENCE_VIDEO_MAX_SIZE`。 | **未挂载**（T-0015 DoD 第 4 条只泛指"强消费 `EVIDENCE_*` 与魔数硬拒"，未覆盖这两点） |
| `P2-04` | 盘点 / 重置脚本同步 | `scripts/data_inventory.py` 的表清单（第 140-160、171-173 行）与 `scripts/reset_test_data.py` 的表清单（第 33-41、97-105、190-198 行）均未包含 `biz_evidence_upload_session` 与 `biz_evidence_upload_chunk`；两表对 `plat_enterprise.id`、`biz_project.id` 带 `RESTRICT` 外键，一旦产生数据，清理测试租户或项目时会被外键拦截。 | **未挂载**（T-0015 DoD 第 8 条为通用表述，未点名这两张新表） |

- **看板现状**：T-0024 状态 `进行中`、当前接球角色 `技术团队`；T-0015（预备卡，状态 `待接手`）DoD 现为 28 条，最新一组来自 T-0026，全文没有 T-0024 相关条目。
- **结论**：5 项中只有 `P1-02` 在 T-0018 侧已有锚点，`P2-01`~`P2-04` 均未写入任何未关闭卡。**在 5 项全部完成三选一挂载并写入关单留痕之前，不得关闭 T-0024。** 建议把 §2 的 `TR-P3-01`、`TR-P3-02` 与专家报告已提及的两条内审低优备注一并挂载。

## 4. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 写门禁与 `DEC-005` 项目四态及仓内既有 `PROJECT_WRITE_FORBIDDEN_IN_STATUS` 写法一致；`docs/03-architecture/` 两处文档更新与 `setting.py` 既有取值一致（照片 10MB、视频 50MB、客户端 2MiB 分片、S3 分片不小于 5MiB）；未触碰 `vendor/`、`src/backend/evidence_contract/` 与 `docs/07-contracts/` 生成物（B6 `--check` 通过）。存在 1 项已由项目负责人拍板、尚待 `ADR-004` 落盘的口径偏差：物理键与 `RULE-03` 的 `B304` 六段路径（见 §3 `P1-02`）。 |
| 2. 模型、迁移与并发 | 通过 | Alembic 单头 `e7f8a9b0c1d2`，`d6e7f8a9b0c1` 建两表、`e7f8a9b0c1d2` 补两个可空租约列，`downgrade` 逐项对称；外键 `RESTRICT` / 级联删除与模型一致。`complete` 以行锁 + `lock_version` 条件更新 + `finalization_token` 原子认领，远端 IO 在独立会话中执行，`done` / `failed` 均以令牌为条件；`create` / `put_chunk` / `complete` 提交后响应的时序保持。`test_migrations.py` 的自举库与模型零漂移守卫通过。测试默认走本地 SQLite 临时库（运行前确认 `TEST_DB_TYPE` 未设置），无连接生产库的路径。 |
| 3. 权限域隔离与安全 | 通过 | 5 条路由全部挂 `require_mp_channel`；会话按 `uuid + tenant_id + created_id` 定位，再校验在职成员与项目任命，跨租户、非成员、非创建人一律拒绝；公开响应不含临时路径与存储节点信息；文件名禁止路径字符、扩展名与 `ContentType` 白名单、分片与全文件 SHA256、文件签名校验、临时目录 `0700` / 文件 `0600` 并拒绝符号链接；远端固化前强制校验桶的版本控制与对象锁，同键异哈希拒绝覆盖，按 `VersionId` 设置法律锁；远端失败响应为通用文案（用例断言不含内部细节）。操作日志对二进制流只记元数据，原始字节不入库。残留的表单解析上限问题见 `TR-P3-01`。 |
| 4. 双轨前端与原型边界 | 通过 | 本轮前端改动全部在轨道 B 的 `src/mp-app/`：类型化上传工具、API 模块、采集工具、Vitest 配置与测试，没有页面或模板改动，未新增 UnoCSS 类名，未触碰 `adapter.ts`、`src/platform-web/` 与 `src/tenant-web/`。`package.json` 新增运行依赖 `js-sha256` 与开发依赖 `vitest`，锁文件同步更新。本轮未重跑移动端测试（见 §5）。 |
| 5. 测试实证与洁净度 | 通过 | 后端 4 组目标套件本次实跑 `39 passed`，操作日志既有安全回归 `4 passed`；新增用例覆盖幂等分片、并发最终化、租约恢复、旧令牌、权限异常、跨租户与渠道、日志不读原始体、非在监门禁、JPEG 尾窗、远端失败 `502`。新增代码中未发现调试输出、`TODO` 或临时文件；证据临时目录位于已被 `.gitignore` 忽略的 `tmp/` 下。 |

## 5. 本次实跑验证与未覆盖声明

- **本次亲自实跑命令与结果**（门禁使用系统 `python3` = 3.14.4；后端测试与 Ruff 使用 `src/backend/.venv`：Python 3.12.12 / pytest 9.0.2 / SQLAlchemy 2.0.51 / Alembic 1.18.4 / Starlette 0.52.1 / FastAPI 0.138.2 / Ruff 0.14.13）：
  - `python3 scripts/tech_self_check.py --base origin/main` → 退出码 `0`，`4 PASS + 1 WARN`（原始摘要见 §1）。
  - `cd src/backend && env -u TEST_DB_TYPE PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider tests/test_evidence_upload.py tests/test_s3_evidence_upload.py tests/test_s3_adapter_paths.py tests/test_migrations.py -q` → **`39 passed in 24.15s`**，退出码 `0`（本地 SQLite + Fake S3 + Mock Redis）。
  - `cd src/backend && .venv/bin/python -m pytest -p no:cacheprovider tests/test_evidence_upload.py -k "test_five_routes_success_envelope_and_raw_body or test_streaming_put_logs_safe_metadata_without_body_read_or_warning or test_modified_content_type_duplicate_put" -q -s` → `3 passed, 22 deselected in 10.82s`，退出码 `0`；输出中 `操作日志采集异常` 0 次、`Stream consumed` 0 次。
  - `cd src/backend && .venv/bin/python -m pytest -p no:cacheprovider tests/test_stage1_security_hardening.py -k "s05 or s01 or log or redact or token" -q` → `4 passed, 2 deselected, 1 warning in 16.88s`，退出码 `0`（`router_class.py` 为全部路由共用，补跑操作日志既有安全回归）。
  - `cd src/backend && .venv/bin/ruff check --no-fix --no-cache <13 个变更 Python 文件>` → `All checks passed!`，退出码 `0`。
  - `grep -rn "withResolvers" src/mp-app/src` → 0 命中。
  - 只读 Git 核验：`git rev-parse HEAD` / `origin/main`、`git log --oneline origin/main..HEAD`、`git diff --stat origin/main...HEAD`、`git diff --name-status HEAD...origin/main`、`git merge-base`、`git merge-base --is-ancestor origin/main HEAD`（否）、`git diff --check`（退出码 `0`）、`git ls-remote origin`。
  - 两次测试后 `git status --short` 与审查前一致（仅 4 个未跟踪 `.env*`），`src/backend/app/alembic/versions/` 无新增文件。
- **本次未实跑 / 未覆盖范围**：
  - 未重跑移动端 Vitest、`vue-tsc`、ESLint 与 `uni build -p mp-weixin`：按任务要求本轮不重跑，相关文件相对专家复验时无变化，专家隔离环境结果为 Vitest `23 passed`、`vue-tsc` 与 ESLint 通过；`pnpm-lock.yaml` 与 `package.json` 的一致性本次也未重新安装验证。
  - 未连接真实 MySQL / Redis：`FOR UPDATE` 行锁、时区比较与多连接并发仍只有 SQLite 单连接模拟。
  - 未执行真实雨云 ROS 写入，沿用 `t0018-real-ros-e2e-verification-2026-12-18.md` 的记录，本轮未重跑也未复核其内容。
  - 未在微信开发者工具或真机运行，`wx.getFileSystemManager().readFile` 与原始 `ArrayBuffer` 请求未实测。
  - 未实际执行合并（受只读约束），"无冲突"是基于变更文件零重叠的推断。
  - 未运行全仓测试，未运行 `ruff format --check`，未改动协同仓与飞书看板。
- **合入后建议的核对项**（由执行合并的一方完成）：合并结果相对 `e2557fd` 的差异应只有 `main` 侧 2 个专家文件；相对 `9950e4d` 的差异应为已批准的 33 个文件；在合并结果上以 `--base 9950e4d` 重跑门禁与上述 4 组目标套件，并刷新协同仓 `STATUS.md` 与看板。
