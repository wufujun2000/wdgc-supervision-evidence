# 提审前技术自审报告（TR-20261218-t0024-expert-remediation-2）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。
> **审查基准**：分支 `feat/t0018-double-layer-upload`，提交 `37ad3f3`（完整 `37ad3f3b86f195a6bc7e55f104eaec0ed7caa998`，对比基线 `origin/main` = `c108e98`，完整 `c108e98f6dbddebeb9878d653c0a90f37f3ccad1`）**加上工作区 7 个未提交修改文件**（本轮追加修复只涉及 `router_class.py`、`mp/evidence/service.py`、`tests/test_evidence_upload.py`，移动端 4 个文件相对首轮未变）｜**协同仓基线水位**：`36b2210`（完整 `36b22100cbc4d03b3fd5e0151beec2c03cfe4dc9`）
> **复核性质**：T-0024 返修第二轮 slow 独立只读内审，只复核首轮报告 `TR-20261218-t0024-expert-remediation.md` 的 `TR-P2-01`、`TR-P3-01` 是否关闭，并核对专家五项原返修没有因追加修复回潮。首轮报告本次未改写、未覆盖（审查时 SHA-256 `d6716c925737fb57655343b53676cd6687050927eea49761a35d1dce4c383b05`）；审查者未参与编码；全程只读，未修改任何源码、测试、配置、协同仓或飞书；本报告为本次唯一写入（新建）。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready with Minor Comments`
- **裁定理由**：确定性硬门禁全部通过（4 PASS + 1 WARN，退出码 0）。首轮 `TR-P2-01` 已关闭：日志路由对未消费、无缓存的非表单请求不再调用 `request.body()`，`Content-Length` 超过 64KiB 直接跳过，否则经 `request.stream()` 最多读取 64KiB+1 字节，超限立即停止并关闭流；改 `Content-Type` 的幂等重复分片在"声明超限"与"无 `Content-Length` 的分块投递"两种情形下均只拉取有界字节，已由仓外一次性探针实跑确认。首轮 `TR-P3-01` 已关闭：项目状态门禁收窄到 create / put / complete 三条写路径，同项目成员在非在监状态下 `GET` / `abort` 可用，非成员与跨租户访问仍被拒绝。专家五项原返修经锚点核对与目标测试重跑均无回潮。未发现 `TR-P0` / `TR-P1` / `TR-P2`，剩余 2 项 `TR-P3` 备注。
- **确定性门禁脚本（完整命令：`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要（原样记录） |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `[PASS] alembic_single_head: 单头正常: e7f8a9b0c1d2 (head)` |
| B6 契约 `--check` | PASS | `[PASS] b6_contract_check: 生成物与 SSOT 一致: docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `[PASS] ruff_readonly_incremental: All checks passed!（增量检查 13 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `[PASS] vendor_zero_touch: 已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `[WARN] sensitive_forbidden_and_cleanliness: 无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`；分别为 `src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`。与首轮相同，属本机环境配置而非返修内容；本次未读取其内容。 |

门禁首行与末行原始输出：`[tech_self_check] repo=<工程仓路径> base=origin/main changed=35`、`[tech_self_check] result=PASS (exit=0)`（`changed` 由首轮 34 增至 35，对应新增的首轮自审报告）。

### 1.1 本轮重点核验结果

| 核验项 | 结论 | 核验锚点与实证 |
| :--- | :---: | :--- |
| 未消费、无缓存的非表单请求不再调用 `request.body()` | 通过 | `src/backend/app/core/router_class.py`：octet-stream 分支（`:191`）保持只记元数据；其余请求仅在"`Content-Length` 未超过 64KiB"时进入 `224` 的有界读取；声明超限在 `:221` 直接记 `omitted`。`_read_bounded_request_body`（`:66` 起）累计最多 64KiB+1 字节，超限 `return None`，`finally` 中对流调用 `aclose()`。全文件已无针对未消费流的 `await request.body()`。 |
| 改 `Content-Type` 的重复 PUT 测试能否捕获原漏洞 | 能 | `test_modified_content_type_duplicate_put_big_body_skips_log_read_and_raw_body`（`tests/test_evidence_upload.py:1097`）用 128KiB 载荷、`image/jpeg` 头重复 PUT，断言分片路径上 `body()` / `form()` 调用数为 0、无 `操作日志采集异常`、落库日志为 `omitted` 且不含原始字节标记。按首轮代码该请求会触发日志器 `request.body()`，用例必然失败，属真实回归保护。 |
| 有界读取在无 `Content-Length` 时的实际表现 | 通过（探针实证） | 见 §4 探针 B2：直接以 ASGI 多消息方式投递 36 × 8KiB，服务端只拉取 9 条消息共 73728 字节（其余 221184 字节未拉取），应用层流被提前关闭，日志记 `omitted`，无告警、无 `Stream consumed`、无生成器关闭异常。该分支目前没有自动化用例（见 `TR-P3-02`）。 |
| 普通缓存 JSON / form 日志保持 | 通过 | 已消费分支逻辑与首轮一致；目标测试断言 `init` 的 JSON 日志仍含 `"body"`；探针 E 经真实登录接口确认表单日志仍含 `"form"`、`password` 已脱敏且明文不在日志中。 |
| create / put / complete 仅在监可写 | 通过 | `service.py:97` 仅在 `require_writable` 时校验项目状态；`:316,383,446,` 三处分别为 `create`、`put_chunk`、`complete` 传入 `require_writable=True`。`test_non_in_supervision_project_blocks_create_put_complete`（3 种状态 × 3 个操作）继续通过。 |
| 同项目成员在非在监状态可 `GET` / `abort` | 通过 | `get()` / `abort()` 走默认 `require_writable=False`。`test_non_in_supervision_project_allows_member_get_and_abort`（`:860`，3 种状态）与 HTTP 级 `test_http_non_in_supervision_project_returns_409_and_allows_get_abort`（`:974`，`GET 200`、`DELETE 200 aborted`、`PUT` / `complete` / `init` 均 `409`）通过。 |
| 跨租户 / 非成员仍被拒绝 | 通过 | 成员资格校验先于状态校验且不受 `require_writable` 影响；既有 `test_cross_tenant_project_user_and_mp_channel_guard` 继续通过（非成员 `get` → `404/403`，外租户 `get` → `404`，未任命项目 `create` → `403`，PC 渠道 → `403`）。 |
| 专家五项原返修无回潮 | 通过 | B-01：octet-stream 分支与首轮用例原样保留，专家原复现用例重跑告警 0 次。B-02：`service.py` 远端失败仍为 `RET.BAD_GATEWAY`，`502 → failed → done` HTTP 用例通过；移动端 4 个文件 diff 行数与首轮完全一致，`EVIDENCE_COMPLETE_TIMEOUT_MS`、`completeOnceWithRefresh`、唯一 `api.complete` 调用点锚点不变。B-03：`withResolvers` 命中 0。P1-01：见上。P1-03：`tail_size = min(expected_size, 65536)` 与文件头校验未动，四例边界用例通过。 |

## 2. 分级问题清单

- **问题分级标准**：
  - `TR-P0-xx`（阻断送审）：硬门禁失败、违反权威基线/安全红线、数据/迁移损坏或核心测试失败；
  - `TR-P1-xx`（建议送审前修复）：边界校验缺口、异常分支漏测、局部代码与规则偏差；
  - `TR-P2-xx`（优化备注）：可读性、注释或非阻塞重构建议。

本变更无 `TR-P0`、无 `TR-P1`、无 `TR-P2` 问题。首轮 `TR-P2-01`、`TR-P3-01` 均已关闭。

### [TR-P3-02] 有界读取的"超限停止并关闭流"分支没有自动化回归用例
- **位置与实证**：`src/backend/app/core/router_class.py:66`。新增用例只覆盖"`Content-Length` 超限直接跳过"分支；`TestClient` 会把生成器请求体整包成单条 ASGI 消息投递（探针 B 实测 `msgs=1`），因此经 `TestClient` 无法触发"多条消息、读到 64KiB+1 即停止"的路径。
- **影响**：该分支目前只由本次仓外探针验证过，后续若有人改动 `_read_bounded_request_body` 的循环或 `aclose()`，现有测试不会失败。
- **最小修复建议**：补一个直接调用 ASGI 应用的用例（自建 `scope` 与逐条返回 `http.request` / `more_body=True` 的 `receive`），断言拉取的消息数对应的字节数不超过 64KiB + 单条消息大小，且日志为 `omitted`。

### [TR-P3-03] 未消费的表单请求仍走无界的 `request.form()`（既有行为，非本次引入）
- **位置与实证**：`src/backend/app/core/router_class.py:208`。探针 F：对无 body 参数的 `abort` 路由以 `application/x-www-form-urlencoded` 携带请求体，日志器仍会调用 `request.form()` 解析；该调用不受 64KiB 上限约束。
- **影响**：与本轮修复前的非表单路径同类，需要已认证用户刻意构造，且自首轮起即存在、不属于专家 `B-01` 的分片场景；本轮按指令只收敛非表单分支。
- **最小修复建议**：后续在调用 `request.form()` 前套用同一套"`Content-Length` 超限跳过、否则有界读取"的判断，或在 `OperationLogRoute` 中约定只复用框架已缓存的表单。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过 | 写门禁范围与 `DEC-005`"新增采集写门禁"及 `project_node` 既有写法一致，读路径不设状态门禁与同文件 `_require_project` 的读法一致；未触碰 `vendor/`、`evidence_contract/` 生成物与 `docs/07-contracts/`。 |
| 2. 模型、迁移与并发 | 通过 | 工作区仍不含模型或迁移改动，Alembic 单头不变；`complete` 的认领、租约与 `failed` / `done` 条件写入未改动。 |
| 3. 权限域隔离与安全 | 通过 | 写路径门禁只增强未放松；读路径成员资格、创建人身份与租户过滤保持。日志器对未消费的非表单请求体读取上限为 64KiB+1 字节，原始二进制不再进入操作日志。 |
| 4. 双轨前端与原型边界 | 不涉及 | 移动端文件相对首轮无变化，本轮未重复运行移动端测试。 |
| 5. 测试实证与洁净度 | 通过 | 后端新增 4 个用例（3 组参数化 + 1 个改头重复 PUT 用例）均能在修复前失败；未发现调试输出、死代码或临时文件混入。 |

## 4. 本次实跑验证与未覆盖声明

- **本次亲自实跑命令与结果**（环境同首轮：门禁用系统 `python3` = 3.14.4；后端测试与 Ruff 用 `src/backend/.venv` Python 3.12.12 / pytest 9.0.2 / Starlette 0.52.1 / FastAPI 0.138.2）：
  - `python3 scripts/tech_self_check.py --base origin/main` → 退出码 `0`，`4 PASS + 1 WARN`（原始摘要见 §1）。
  - `cd src/backend && .venv/bin/python -m pytest -v -p no:cacheprovider tests/test_evidence_upload.py tests/test_s3_evidence_upload.py tests/test_s3_adapter_paths.py tests/test_migrations.py` → **`39 passed in 23.57s`**，退出码 `0`（`test_evidence_upload` 25、`test_s3_evidence_upload` 8、`test_s3_adapter_paths` 5、`test_migrations` 1；本地 SQLite + Fake S3 + Mock Redis）。
  - 专家原 `B-01` 复现用例重跑：`.venv/bin/python -m pytest -s -p no:cacheprovider tests/test_evidence_upload.py -k test_five_routes_success_envelope_and_raw_body` → `1 passed, 24 deselected`；输出中 `操作日志采集异常` 0 次、`Stream consumed` 0 次、`WARNING` / `ERROR` 级日志 0 行。
  - `cd src/backend && .venv/bin/ruff check app/core/router_class.py app/modules/mp/evidence/service.py tests/test_evidence_upload.py` → `All checks passed!`，退出码 `0`。`ruff format --check` 仍提示 3 个文件需重排，与首轮结论相同（`37ad3f3` 上已是该状态，仓内未启用该检查），不构成问题。
  - `grep -rn withResolvers src/mp-app/src` → 命中 0。
  - 仓外一次性探针（临时 pytest 文件，以 `-p conftest` 复用测试夹具，运行后已删除；审查后 `git status --short` 与审查前一致）：
    - A：幂等重复 PUT，`Content-Type: image/jpeg`，`Content-Length=204805` → 服务端从传输层拉取 0 字节，`body()` / `form()` 调用 0 次，日志为 `{"content_type": "image/jpeg", "content_length": "204805", "body": "omitted", ...}`。
    - B：同上但无 `Content-Length`、300KiB 请求体（`TestClient` 实际整包为 1 条消息）→ 状态 200，`body()` 调用 0 次，日志为 `omitted`。
    - B2：直接调用 ASGI 应用，36 × 8KiB 逐条投递、无 `Content-Length` → 状态 200，仅拉取 9 条消息共 73728 字节，应用层流提前关闭，日志为 `omitted`。
    - C：同上但约 1KiB → 全部读取（882 字节）并按非 JSON 文本记入 `body`，与既有小请求体日志行为一致。
    - D / E：`init` 的 JSON 日志含 `"body"`；真实登录接口的表单日志含 `"form"`、`password` 为 `******`、明文不存在。
    - F：无 body 参数的 `abort` 路由携带 urlencoded 请求体 → 日志器调用 `request.form()` 并记录 `"form"`（见 `TR-P3-03`）。
    - 探针全程 `操作日志采集异常`、`Stream consumed`、`GeneratorExit` 相关异常均为 0 次。
- **本次未实跑 / 未覆盖范围**：
  - 未连接真实 MySQL / Redis，行锁与并发仍由 SQLite 单连接模拟。
  - 未执行真实雨云 ROS / S3 写入。
  - 未在微信开发者工具或真机运行；本轮按要求未重跑移动端 Vitest、`vue-tsc`、ESLint（相关文件相对首轮未变，首轮结果见首份报告）。
  - 有界读取在真实 uvicorn / 反向代理下的连接关闭行为未实测（探针基于 TestClient 与直接 ASGI 调用）。
  - 未运行全仓测试，未改动协同仓与飞书看板。
