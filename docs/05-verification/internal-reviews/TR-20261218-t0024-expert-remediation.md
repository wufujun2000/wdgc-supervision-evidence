# 提审前技术自审报告（TR-20261218-t0024-expert-remediation）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。
> **审查基准**：分支 `feat/t0018-double-layer-upload`，提交 `37ad3f3`（完整 `37ad3f3b86f195a6bc7e55f104eaec0ed7caa998`，对比基线 `origin/main` = `c108e98`，完整 `c108e98f6dbddebeb9878d653c0a90f37f3ccad1`）**加上工作区 7 个未提交修改文件**（`router_class.py`、`mp/evidence/service.py`、`tests/test_evidence_upload.py`、`module_evidence/index.ts`、`evidenceUpload.ts` 及 2 个 Vitest 文件，`+460 / -64`）｜**协同仓基线水位**：`36b2210`（完整 `36b22100cbc4d03b3fd5e0151beec2c03cfe4dc9`）
> **复核性质**：T-0024 返修 slow 独立只读内审，只复核专家报告 `E-review-t0018-double-layer-upload-2026-12-18.md`（`c108e98`，未改动）列出的 `B-01`、`B-02`、`B-03`、`P1-01`、`P1-03` 五项是否在工作区修复中真实关闭。审查者未参与编码；全程只读，未修改任何源码、测试、配置、协同仓或飞书；本报告为本次唯一写入（新建，未覆盖任何历史报告）。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready with Minor Comments`
- **裁定理由**：确定性硬门禁全部通过（4 PASS + 1 WARN，退出码 0）。专家五项返修均经源码逐行核对与目标测试实跑确认关闭：`B-01` 正常分片与幂等重复分片均不再读取原始 body、不再产生 `操作日志采集异常`；`B-02` 移动端 `complete` 改为 15 分钟超时且 `409`/网络/超时/`5xx` 一律先 `GET` 再分支（`api.complete` 全文件仅剩 1 处调用，无盲目重放），后端远端固化失败改为 HTTP `502` 且 `failed` 状态可持久化恢复；`B-03` `src/mp-app/src` 检索 `withResolvers` 命中 0；`P1-01`、`P1-03` 按专家口径落地并有针对性测试。未发现 `TR-P0` / `TR-P1`。剩余 1 项 `TR-P2`（`B-01` 修复以客户端可控的 `Content-Type` 头为判据，刻意改头的幂等重复分片仍可触发日志器整块读取 body）与 1 项 `TR-P3`，均不阻断送审。
- **确定性门禁脚本（完整命令：`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要（原样记录） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: e7f8a9b0c1d2 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 13 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`；分别为 `src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`（`git status` 另见白名单内的 `src/platform-web/.env`）。均为本机环境配置，非本次返修内容；本次未读取其内容。 |

门禁首行与末行原始输出：`[tech_self_check] repo=<工程仓路径> base=origin/main changed=34`、`[tech_self_check] result=PASS (exit=0)`。

### 1.1 专家五项返修逐项核验

| 专家项 | 结论 | 核验锚点与实证 |
| :--- | :---: | :--- |
| `B-01` 日志路由与流式分片冲突 | 已关闭（留 1 项 `TR-P2-01`） | `src/backend/app/core/router_class.py:167-169` 对 `application/octet-stream` 只记 `content_type` / `content_length` / `path_params`；`:172-183` 流已消费时仅复用框架缓存的 `_body` / `__form`（Starlette `0.52.1` 的 `body()` / `form()` 会写入缓存），否则只记元数据；`:185`、`:189` 的 `await request.form()` / `request.body()` 仅在"流未消费且非二进制类型"时可达。新增 `test_streaming_put_logs_safe_metadata_without_body_read_or_warning`（`tests/test_evidence_upload.py:973`）同时覆盖首次 PUT 与幂等重复 PUT：断言二者均无 `操作日志采集异常`、octet-stream 请求上 `body()` / `form()` 调用数为 0、落库日志为 `stream consumed` / `omitted` 且不含原始字节标记、`init` 的 JSON 请求仍记录 `"body"`。专家原复现用例重跑见 §4 第 3 项，告警数为 0。 |
| `B-02` `complete` 超时与 `409` 契约断裂 | 已关闭 | 移动端：`src/mp-app/src/api/module_evidence/index.ts:5,67` 显式 `timeout: 15 * 60 * 1000`；`src/mp-app/src/http/adapters/alova.ts:118-121` 的 `beforeRequest` 把 `meta.timeout` 复制到 `config.timeout`，`@alova/adapter-uniapp@2.0.16` 再把 `timeout` 透传给 `uni.request`，长超时未被忽略。`src/mp-app/src/utils/evidenceUpload.ts:256-275` 新增 `completeOnceWithRefresh`：`409`、网络错误、超时、`5xx` 一律经 `requestWithRetry(api.get)` 刷新会话后再进入 `done` / `remote_uploading`（继续轮询）/ `failed`（抛出服务端文案并保留会话）分支；非 `409` 的 `4xx` 直接抛出、不 `GET`、不重放。`api.complete` 在 `evidenceUpload.ts` 全文件仅 `:266` 一处调用，旧的 `requestWithRetry(..., () => api.complete(...))` 已删除。后端：`service.py:547` 远端固化失败由 `RET.ERROR` 改为 `RET.BAD_GATEWAY`；`failed` 状态在抛出前已通过独立的 `remote_db` 会话提交（`service.py:531-545`），请求级 `db_getter` 事务回滚不影响该提交。`test_http_complete_upstream_failure_returns_502_and_recovers`（`:917`，每请求独立会话）实证 `502 → GET failed → complete done`。 |
| `B-03` `Promise.withResolvers` 兼容 | 已关闭 | `grep -rn withResolvers src/mp-app/src` 命中 0（含测试）。`evidenceUpload.ts:141-157` 与 `:458-462` 改为 ES6 `new Promise`；`vue-tsc`、ESLint、Vitest 全绿。 |
| `P1-01` 项目状态写门禁 | 已关闭（留 1 项 `TR-P3-01`） | `service.py:66-94`：`_ensure_project_member` 改为返回 `BizProjectModel.status`，非 `IN_SUPERVISION` 抛 `409` + `error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS`；该函数被 `create`（经 `_identity_for_project`）与 `_get`（`put_chunk` / `complete` 的入口，`:258`）共同调用，create / put / complete 三条写路径均被拦截。`test_non_in_supervision_project_blocks_create_put_complete`（`:860`，筹备中 / 已停工 / 已竣工 × 三操作）与 `test_http_non_in_supervision_project_returns_409`（`:951`）覆盖。与协同仓 `DEC-005`"明确已停工 / 已竣工的新增采集写门禁边界"及 `project_node/service.py:321-331` 既有写法一致。 |
| `P1-03` JPEG 尾部 64KB 窗口 | 已关闭 | `service.py:187-192`：文件头 `b"\xff\xd8\xff"` 校验不变；尾部读取 `min(expected_size, 65536)` 字节并判断 `b"\xff\xd9" in tail`。PDF（1KB `%%EOF`）与 MP4（`ftyp`）分支未改动。`test_jpeg_complete_validates_bounded_tail_window`（`:833`）四例：厂商追加字节通过、窗口内 `65534` 字节通过、窗口外 `65535` 字节拒绝、无 EOI 拒绝，边界精确。 |

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。

本变更无 `TR-P0`、无 `TR-P1` 问题。

### [TR-P2-01] `B-01` 修复以 `Content-Type` 头为判据，改头发送的幂等重复分片仍会让日志器整块读取 body
- **位置与实证**：`src/backend/app/core/router_class.py:167`（仅 `application/octet-stream` 跳过读取）、`:189`（其余未消费流落到 `_log_body(await request.body())`）；`src/backend/app/modules/mp/evidence/controller.py:56` 的分片路由不校验请求 `Content-Type`；`service.py` 幂等命中分支未消费 `request.stream()` 即返回。
- **触发与影响**：已认证且为会话创建者的项目成员，对已登记分片重复 `PUT` 并把 `Content-Type` 换成任意非 octet-stream 值（如 `image/jpeg`），路由幂等早退、流未消费，日志器随后 `await request.body()` 把完整请求体读入内存，绕过 `_read_exact_chunk` 的"超限即拒"流式护栏。审查者用一次性探针（写在仓库外 `/tmp`，运行后已删除，仓库零改动）实跑确认：同一分片 octet-stream 重复 PUT 时 `request.body()` 调用 0 次；改 `image/jpeg` 重复 PUT 时日志器调用 `request.body()` 并缓冲了全部 4096 字节载荷。正常移动端固定发送 octet-stream，不受影响；早期报错路径因异常先于日志采集抛出，亦不触发读取。
- **违反口径**：专家 `B-01` "幂等早退绕过流式护栏触发无界 `await request.body()`"的完整闭环意图；本次修复按专家最小方案以请求头为判据，该判据由客户端控制。
- **最小修复建议**：在日志路由内对"流未消费且非表单"的分支改为经 `request.stream()` 有界读取（例如累计超过 64KiB 即停止并记 `"omitted"`），从根本上不依赖请求头；或在 `:167` 的条件上并上"`request.method == "PUT"` 且流未消费"。同时把 `test_streaming_put_logs_safe_metadata_without_body_read_or_warning` 的重复 PUT 用例增加一组非 octet-stream 请求头，断言 `binary_reads == []`。

### [TR-P3-01] 项目状态门禁同时拦截了只读 `GET` 与清理用 `DELETE`，提示文案仍为"写入"
- **位置与实证**：`service.py:89-94` 位于 `_ensure_project_member`，而该函数被 `get()` / `abort()` 共用的 `_get()` 调用；项目转为非在监后，移动端对既有会话的 `GET` 与 `abort` 均返回 `409` 且文案为"仅在监状态项目允许写入证据上传会话"。
- **影响**：项目停工 / 竣工期间客户端无法查询或主动终止既有会话，本地持久化的会话条目要等项目恢复在监后才会被 `expired` / `aborted` 分支清理；服务端临时文件仍由 `_cleanup_expired` 按 24 小时过期回收，无数据风险。属设计取舍，仅提示确认是否有意覆盖读路径，若有意保留建议微调文案。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | `P1-01` 与 `DEC-005` 写门禁口径及 `project_node` 既有 `409 + PROJECT_WRITE_FORBIDDEN_IN_STATUS` 写法一致；`P1-03` 为负责人拍板口径；未触碰 `vendor/`、`src/backend/evidence_contract/` 生成物与 `docs/07-contracts/`；`B6 --check` 零漂移。 |
| 2. 模型、迁移与并发 | 通过 | 工作区 7 个文件不含模型或迁移改动，Alembic 保持单头 `e7f8a9b0c1d2`；`test_migrations.py::test_bootstrap_matches_metadata` 通过。`complete` 的认领提交、远端 IO 脱离主事务、`failed` / `done` 以 `remote_uploading + finalization_token` 为条件的写法未改动；`502` 改动只影响错误码映射。 |
| 3. 权限域隔离与安全 | 通过（见 `TR-P2-01`） | 五条路由仍全部挂 `require_mp_channel` 并校验租户上下文、在职成员、项目任命、创建人身份；新增项目状态门禁后越权面只减不增。二进制分片不再进入操作日志，日志中仅出现 `content_type` / `content_length` / `path_params`；`502` 响应不含存储端点信息（测试断言 `"secret" not in response.text`）。JPEG 放宽仅限尾部 64KB 查找 EOI，文件头、SHA256 全量校验与 PDF / MP4 校验不变。无硬编码密钥。 |
| 4. 双轨前端与原型边界 | 通过 | 仅改动 `src/mp-app/` 的 API 模块、上传工具及其测试；未触碰 `adapter.ts`、未新增页面或样式类；`alova.ts` 防腐层既有 `meta.timeout` 机制被复用，未新增第二套约定。 |
| 5. 测试实证与洁净度 | 通过 | 后端新增 6 个测试函数（含 3 组参数化，共 8 个用例）、移动端新增 5 个用例并替换 1 个已失效的"网络失败即重放 complete"旧用例，均针对消费者可见行为且能在修复前失败。未发现调试输出、死代码或临时文件混入。 |

## 4. 本次实跑验证与未覆盖声明

- **本次亲自实跑命令与结果**（环境：Linux x86_64；门禁用系统 `python3` = 3.14.4，后端测试与 Ruff 用 `src/backend/.venv` Python 3.12.12 / pytest 9.0.2 / Starlette 0.52.1 / FastAPI 0.138.2；移动端 Node v26.13.0 / Vitest 2.1.9）：
  - `python3 scripts/tech_self_check.py --base origin/main` → 退出码 `0`，`4 PASS + 1 WARN`（原始摘要见 §1）。
  - `cd src/backend && .venv/bin/python -m pytest -v -p no:cacheprovider tests/test_evidence_upload.py tests/test_s3_evidence_upload.py tests/test_s3_adapter_paths.py tests/test_migrations.py` → **`35 passed in 21.76s`**，退出码 `0`（`test_evidence_upload` 21、`test_s3_evidence_upload` 8、`test_s3_adapter_paths` 5、`test_migrations` 1；本地 SQLite + Fake S3 + Mock Redis）。
  - 专家原 `B-01` 复现用例重跑：`cd src/backend && .venv/bin/python -m pytest -s -p no:cacheprovider tests/test_evidence_upload.py -k test_five_routes_success_envelope_and_raw_body` → `1 passed, 20 deselected`；输出中 `操作日志采集异常` 出现 **0** 次、`Stream consumed` 出现 **0** 次、无 `WARNING` / `ERROR` 级日志行。
  - `cd src/backend && .venv/bin/ruff check app/core/router_class.py app/modules/mp/evidence/service.py tests/test_evidence_upload.py` → `All checks passed!`，退出码 `0`。附带只读执行 `ruff format --check` 提示 3 个文件"Would reformat"；经 `git show HEAD:<file> | ruff format --check --stdin-filename` 核对，三者在 `37ad3f3` 上已是同样状态，且仓内门禁与脚本均未启用 `ruff format`，属既有现状，不构成问题。
  - `cd src/mp-app && node_modules/.bin/vitest run src/utils/__tests__/evidenceMultipartApi.test.ts src/utils/__tests__/evidenceUpload.test.ts` → **`Test Files 2 passed (2)`，`Tests 23 passed (23)`**（2 + 21），退出码 `0`。
  - `cd src/mp-app && node_modules/.bin/vue-tsc --noEmit` → 无输出，退出码 `0`。
  - `cd src/mp-app && node_modules/.bin/eslint src/api/module_evidence/index.ts src/utils/evidenceUpload.ts src/utils/__tests__/evidenceMultipartApi.test.ts src/utils/__tests__/evidenceUpload.test.ts` → 无输出，退出码 `0`。
  - `grep -rn withResolvers src/mp-app/src` → 命中 0。
  - `TR-P2-01` 一次性探针（仓库外临时 pytest 文件，以 `-p conftest` 复用测试夹具，运行后已删除）：首次 octet-stream PUT 与 octet-stream 幂等重复 PUT 均未触发 `request.body()`；`image/jpeg` 幂等重复 PUT 触发日志器 `request.body()` 并缓冲 4096 字节；不存在的会话返回 `404` 且未触发读取。审查后 `git status --short` 与审查前一致。
- **本次未实跑 / 未覆盖范围**：
  - 未连接真实 MySQL / Redis：`FOR UPDATE` 行锁、多连接并发与唯一约束冲突仅由 SQLite 单连接模拟覆盖。
  - 未执行真实雨云 ROS / S3 写入：远端固化、Legal Hold、`502` 恢复链路均基于 Fake S3。
  - 未在微信开发者工具或真机运行：`uni.request` 对 15 分钟超时在真实基础库上的实际表现、`readFile(position/length)`、弱网断连、多机型 JPEG 实拍（`P1-03`）均未验证；`uni build -p mp-weixin` 未重跑。
  - 未验证反向代理 / 网关对长耗时 `complete` 请求的超时行为；当前设计依赖"客户端失败后 `GET` 刷新"兜底，该兜底已由单测覆盖。
  - 未运行全仓测试、未改动协同仓与飞书看板。
