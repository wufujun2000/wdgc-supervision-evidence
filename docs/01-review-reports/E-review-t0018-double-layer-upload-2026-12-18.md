# `T-0024` `T-0018` 双层分片与真实 ROS 端到端联调独立复核报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0024`**（`P1-本周必做`，关联主调研卡 **`T-0018`**） |
| 复核对象 | 工程仓分支 **`origin/feat/t0018-double-layer-upload`**（送审 Commit **`37ad3f3b86f195a6bc7e55f104eaec0ed7caa998`**，含 `8ab44eb` / `1b4a121` / `6ba28ac` / `37ad3f3`，基于 `origin/main @ 89dfedf`；合计变更 **`29` 个文件、`+3690 / -47` 行**，`FF_MERGE_OK`；严守双角色视角隔离红线跳过 `docs/99-session-handoff/tech/`，逐文件审查全部变更） |
| 复核依据 | ① 协同仓权威基线 [`DEC-004`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-004-D1新契约结构拍板与双00目录裁决.md)、[`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md)、[`RULE-03`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md)（`2026-12-03-dec005-v2`）与 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)（`a97d21f`）；<br>② 工程仓待审验证报告 [`t0018-double-layer-upload-verification-2026-12-18.md`](../05-verification/t0018-double-layer-upload-verification-2026-12-18.md)、[`t0018-real-ros-e2e-verification-2026-12-18.md`](../05-verification/t0018-real-ros-e2e-verification-2026-12-18.md)、[`t0018-rainyun-ros-object-lock-verification-2026-12-18.md`](../05-verification/t0018-rainyun-ros-object-lock-verification-2026-12-18.md) 与三轮技术自审 `docs/05-verification/internal-reviews/TR-20261218-t0018-double-layer-upload{,-2,-3}.md`；<br>③ 飞书看板 `T-0024` DoD 与 **2026-12-18 项目负责人拍板确认口径**。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、测试代码或协同仓需求正文；在被 `.gitignore` 忽略的 `tmp/wt-t0024`（detached HEAD `@ 37ad3f3`）与 `tmp/.venv`（Python `3.12.11`）隔离环境中完成，验证完毕后已彻底清理临时环境：<br>1. 逐文件审阅 `89dfedf..37ad3f3` 全部 29 个变更文件及对应基础设施（`router_class.py`、`dependencies.py`、`exceptions.py`、`setting.py`、`alova.ts` 等）；<br>2. 本地实跑 `scripts/tech_self_check.py --base origin/main`（退出码 `0`）、`alembic heads`（单头 `e7f8a9b0c1d2`）与独立 SQLite `c5d6e7f8a9b0 → d6e7f8a9b0c1 → head → d6e7f8a9b0c1 → c5d6e7f8a9b0 → head` 完整升降级往返、B6 契约 `--check`、Ruff 12 文件只读检查、后端 4 组套件 **`27 passed in 18.74s`**（含 HTTP 路由流式日志复现探针）、移动端 Vitest **`19 passed (2 files, 2.12s)`**、`npx vue-tsc --noEmit` 与变更 5 文件 `npx eslint`；<br>3. 如实标注环境与边界：本机为 Intel Mac（`x86_64`），`tmp/.venv` 临时使用预编译 `cryptography==48.0.1` 替代 `uv.lock` 中无 `macosx_x86_64` wheel 的 `50.0.0`（零改仓内文件）；本机无运行中 Docker / MySQL 8.0 / Redis，无微信开发者工具/物理真机及 ROS 密钥（未重跑真实云端写入与 `uni build -p mp-weixin`）。 |
| **裁定结论** | **`Request Changes` —— 3 项阻塞项（`B-01`~`B-03`）＋ 2 项本轮要求一并修复的中优项（`P1-01`、`P1-03`）＋ 1 项已拍板架构衔接定案（`P1-02` 选项 A，不阻塞本轮返修）＋ 4 项低优备注（`P2-01`~`P2-04`）**<br>本轮返修须关闭 **`B-01`、`B-02`、`B-03`、`P1-01`、`P1-03`** 共 5 项后由专家快速复验放行；**`T-0018` 最终选型已锁定雨云 ROS（正式豁免阿里云 OSS 对照），仍保持 `进行中`，不得据此报告提前关单**。 |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：技术团队这次搭出的“手机端按 2MB 分片传给后端聚合、后端再按 5MB 分片传给对象存储并打不可删法律锁”的整体架构思路扎实，权限校验、文件防篡改、断点续传基础逻辑、数据库迁移往返以及真实雨云 ROS 20/20 联调证据都很严谨，并且诚实标明了未覆盖边界、没有抢跑关掉 `T-0018`。但专家独立审查加实跑发现了 **3 个三轮技术自审均漏掉的真实硬伤**：① 后端每收到一个 2MB 视频/照片分片，公共操作日志中间件就会报错刷告警，且在重复分片场景下可能绕过流式大小限制把超大二进制包整块读进内存；② 小程序端请求后端“合并并上传云端”接口漏配了长超时（沿用默认 10 秒），而真实上传几十 MB 视频到对象存储经常超过 10 秒，超时重试会直接撞上服务端 `409` 报错中断，根本走不到写好的轮询恢复逻辑；③ 小程序上传工具使用了 2024 年才新增的 `Promise.withResolvers` 语法，在存量安卓或旧版 iOS 微信小程序基础库上会直接报错崩溃。这 3 个问题连同“仅允许在监状态项目上传（`P1-01`）”与“照片尾部字节放宽窗口检查防止误杀真机照片（`P1-03`）”修复成本很低，经项目负责人拍板，本轮返修一并解决这 5 项后再快速复验放行。
- **【精准口径与锚点（给 Agent/开发看）】**：分支 `origin/feat/t0018-double-layer-upload @ 37ad3f3` 完成客户端 2MiB 断点续传、私有聚合（POSIX `0700`/`0600`）、服务端 5MiB S3 Multipart、15 分钟最终化租约 + `finalization_token` 原子认领、两段独立 Alembic 迁移（`d6e7f8a9b0c1` → `e7f8a9b0c1d2`）及真实 ROS 20/20 联调举证。独立审查与实跑检出 3 项 P0（`B-01` `OperationLogRoute` 流式冲突与幂等早退绕过流控、`B-02` `complete()` 10s 超时与 409 状态机跨端契约断裂、`B-03` ES2024 `Promise.withResolvers` 运行时兼容风险）与 2 项负责人指定本轮并修 P1（`P1-01` `BizProjectModel.status == IN_SUPERVISION` 写门禁、`P1-03` JPEG 尾 `b"\xff\xd9"` 64KB 窗口校验）。同步记录 **2026-12-18 项目负责人拍板口径**：① `P1-02` 采用 **选项 A（物理解耦）**——底层对象存储物理键统一保持纯 ASCII 不可变键（`evidence/{tenant_id}/{project_id}/{session_uuid}{ext}`），业务表存储规范 6 段 `B304` 逻辑归档路径且导出严格按 `B304` 六段目录组织（后续在 `T-0018` `ADR-004` / `T-0015` 同步微调 `ADR-002` 与 `RULE-03 §6.3/§6.4`，不阻塞本轮返修）；② 一期正式豁免阿里云 OSS 对照，方向锁定雨云 ROS。

---

## 二、六大核心交付维度核验摘要

| 维度 | 核验结论 | 实证与锚点（`origin/feat/t0018-double-layer-upload @ 37ad3f3`） |
| :--- | :---: | :--- |
| **1. 双层分片架构与 S3 保护** | **PASS（`P1-02` 已定案选项 A）** | `service.py:305,502-514`、`s3_adapter.py:106-161`：客户端固定 2MiB 聚合后服务端局部覆写 `multipart_part_size=5`/`concurrency=2`/`memory_budget=32`（未降通用 S3 5MB 下限）；上传前强制核验 `Versioning=Enabled` 与 `ObjectLockEnabled=Enabled`，同键同 SHA 复用、异 SHA 拒覆盖，按 `VersionId` 设置 `LegalHold=ON`。 |
| **2. 权限、通道与租户隔离** | **有缺口（见 `P1-01`）** | 5 路由全挂 `Depends(require_mp_channel)`；强制核验租户上下文、在职成员、项目任命、创建人（`created_id == user_id`）及非只读上下文；公开响应严格屏蔽 `temp_path`/`storage_node_id`/密钥。但 `_ensure_project_member`（`service.py:64-85`）未校验 `BizProjectModel.status == IN_SUPERVISION(0)`（见 `P1-01`）。 |
| **3. 迁移、并发与恢复状态机** | **PASS（跨端断层见 `B-02`）** | `d6e7f8a9b0c1` 保持原样，独立追加 `e7f8a9b0c1d2` 补租约字段，单头正常且专家独立全链升降级往返通过；远端 IO 脱离主事务，15 分钟租约 + `finalization_token` 条件更新防旧令牌覆写；POSIX `0700`/`0600` + `O_EXCL`/`O_NOFOLLOW` fail-closed；`init`/`chunk`/`abort` 响应前提交关闭读旧事务竞态。 |
| **4. 中间件与流式安全** | **FAIL（见 `B-01`）** | `EvidenceUploadRouter` 挂载 `OperationLogRoute`，与 `PUT /chunks/{chunk_index}` 消费 `request.stream()` 冲突，专家实跑复现每次 PUT 必打 `操作日志采集异常` 告警，且幂等早退绕过流式护栏触发无界 `await request.body()`。 |
| **5. 移动端执行器与跨端契约** | **FAIL（见 `B-02`、`B-03`）** | Vitest `19 passed`、`vue-tsc` 与 ESLint 均通过，但存在 `complete()` 默认 10s 超时 + 漏捕 409 转轮询契约断层（`B-02`）及 ES2024 `Promise.withResolvers` 旧基础库崩溃风险（`B-03`）。 |
| **6. 真实 ROS 证据与红线洁净度** | **PASS** | `t0018-real-ros-e2e-verification-2026-12-18.md` 记录完整（12MiB MP4 → 6×2MiB → 3×5/5/2MiB、SHA256、VersionId、Legal Hold ON、AccessDenied 403、清理至 0 版本与 0 DeleteMarker），诚实标明边界未提前关 `T-0018`；`vendor/` 与禁改区改动数为 0。 |

---

## 三、分级问题清单（双层表达）

### 3.1 本轮返修必清阻塞项（Blocker / P0，3 项）

#### `[B-01]` `OperationLogRoute` 与 `PUT /chunks/{chunk_index}` 流式读取冲突：每次分片必报错且幂等早退可绕过流式体积护栏

- **【通俗说明（给人看）】**：后端统一的操作日志记录器会在接口返回后再去读一遍请求体。但 2MB 证据分片接口采用了流式边收边写，请求体读完后日志器再去读就会直接报错刷告警、丢失操作日志；更危险的是，如果遇到重复上传的分片（接口提前返回、还没读流），日志器会把发过来的整个原始二进制流毫无限制地一口气读进内存，容易被恶意大包打爆服务内存。
- **【精准口径与锚点（给 Agent/开发看）】**：
  - **位置与实证**：`src/backend/app/modules/mp/evidence/controller.py:17-21,47-59`（`route_class=OperationLogRoute` 且 `put_evidence_chunk` 消费 `request.stream()`）、`src/backend/app/core/router_class.py:134-165,202-203`、`src/backend/app/config/setting.py:195-202`（`OPERATION_RECORD_METHOD` 含 `"PUT"`）、`src/backend/app/modules/mp/evidence/service.py:378-381`（幂等命中未读 `stream` 即返回）。
  - **专家实跑复现**：在 `tmp/wt-t0024` 实跑 `pytest -s tests/test_evidence_upload.py -k test_five_routes_success_envelope_and_raw_body`，两次分片 `PUT` 均触发：
    `WARNING | app.core.router_class:custom_route_handler:203 - 操作日志采集异常: /mp/evidence/multipart/.../chunks/1` 与 `.../chunks/0`（Starlette `RuntimeError: Stream consumed`）。
  - **最小可行修复**：在 `router_class.py` 中对二进制流 `Content-Type`（如 `application/octet-stream`）或已消费流（`getattr(request, "_stream_consumed", False)`）跳过 `await request.body()`，仅记录 `path_params` 与 `Content-Length` 元数据（或为 `EvidenceUploadRouter` 独立指定不读取二进制 body 的操作日志路由子类）。
  - **复验标准**：新增/扩展 HTTP 路由测试同时覆盖「正常分片上传」与「幂等重复分片上传」，断言两者均无 `操作日志采集异常` 告警且幂等请求不读取原始二进制 body。

#### `[B-02]` 前后端 `complete()` 超时与 `409` 状态机契约断裂：真实大视频超 10 秒即重试撞 `409` 失败，轮询恢复不可达

- **【通俗说明（给人看）】**：小程序发起“合并并固化到云端”请求时忘了配长超时，沿用的仍是全局默认的 10 秒，但后端把 10~50MB 现场视频同步传给云对象存储往往超过 10 秒。10 秒一到，小程序以为断网就自动重发第二次合并请求，此时后端正忙着往云端传，就会回“409 冲突请勿重复合并”；偏偏小程序的合并逻辑没接住这个 409 去转成查进度轮询，而是直接报错中断，导致大视频明明后端正在正常传云端，手机上却直接提示上传失败。
- **【精准口径与锚点（给 Agent/开发看）】**：
  - **位置与实证**：`src/mp-app/src/http/adapters/alova.ts:111`（全局默认 `timeout: 10000`）、`src/mp-app/src/api/module_evidence/index.ts:64-68`（`complete()` 未设 `meta.timeout`）、`src/mp-app/src/utils/evidenceUpload.ts:400-407`（调用 `api.complete(sessionId)` 未捕获 `409` 刷新状态并转入 `L409-435` 轮询）、`src/backend/app/modules/mp/evidence/service.py:418-565`（真实后端 `complete()` 同步传 S3，永远不会 HTTP 200 返回 `status='remote_uploading'`，并发/重试返回 HTTP `409`；且 `L537` 远端失败用默认 `RET.ERROR` 映射为 HTTP `400`，被客户端 `retryable = status === undefined || status >= 500` 判定为不可重试）、`src/mp-app/src/utils/__tests__/evidenceUpload.test.ts:300-303,375-379`（单测伪造了真实后端不会返回的 HTTP 200 `remote_uploading`/`failed`，掩盖该契约断层）。
  - **最小可行修复**：
    1. `EvidenceMultipartAPI.complete` 显式配置合理长超时（如 `EVIDENCE_COMPLETE_TIMEOUT_MS`）；
    2. `evidenceUpload.ts:400-403` 调用 `api.complete(sessionId)` 时：若遇到 `409`，立即调用 `api.get(sessionId)` 刷新状态并进入后续 `remote_uploading` 轮询与租约恢复流程（若已 `done` 则直接返回）；在网络/超时重试前亦优先 `get` 探查状态避免盲目重放；
    3. 后端 `service.py:537` 将对象存储固化失败由 `RET.ERROR`（HTTP 400）改为 5xx 错误码（如 `RET.BAD_GATEWAY` / `RET.SERVICE_UNAVAILABLE`），正确区分服务端/上游故障与客户端参数错误；
    4. 移动端单测禁止仅以 HTTP 200 `remote_uploading` 覆盖，补充「`complete` 首次超时 → 重试/并发撞 `409` → `get` 返回 `remote_uploading` → 轮询至 `done`」真实契约测试。
  - **复验标准**：客户端单测与后端错误状态码断言全部通过；`evidenceUpload.ts` 不再出现 `complete` 撞 `409` 直接报错中断路径。

#### `[B-03]` 移动端使用 ES2024 `Promise.withResolvers`，存量微信小程序基础库/旧真机运行时直接崩溃

- **【通俗说明（给人看）】**：小程序上传代码里直接写了 2024 年才新加的 `Promise.withResolvers` 语法，在开发机新版 Node 上跑单元测试没问题，但项目打包并没有给这个新语法做兼容补丁。拿到工地监理常用的老旧安卓手机或旧版 iOS 微信基础库上，一读取现场照片/视频就会直接报错崩溃，完全传不上去。
- **【精准口径与锚点（给 Agent/开发看）】**：
  - **位置与实证**：`src/mp-app/src/utils/evidenceUpload.ts:145`（`createWeixinEvidenceFileReader().read`）与 `:450`（默认 `sleep`）；全仓 `src/mp-app/` 检索 `withResolvers` 仅命中此两处。`src/mp-app/tsconfig.json:4` 因 `"lib": ["ESNext", "DOM", "DOM.Iterable"]` 放过类型检查，`vite.config.ts` 与 `manifest.config.ts` 均无 ES2024 stdlib polyfill。
  - **最小可行修复**：两处替换为标准 ES6 `new Promise<ArrayBuffer>((resolve, reject) => { ... })` 与 `new Promise<void>(resolve => setTimeout(resolve, milliseconds))`。
  - **复验标准**：`src/mp-app/src/` 全局检索 `withResolvers` 命中数为 `0`，且 `vitest` / `vue-tsc` / `eslint` / `uni build -p mp-weixin` 全绿。

---

### 3.2 本轮负责人要求一并修复的中优项（Minor / P1，2 项）

#### `[P1-01]` 缺失项目生命周期状态写门禁（防止向筹备中/已停工/已竣工项目上传并打上不可删 WORM 锁）

- **【通俗说明】**：系统已拍板规定只有“在监”状态的项目才允许现场采集上传，“筹备中、已停工、已竣工”的项目禁止新增采证。但这次新增的分片上传接口只查了是不是项目成员、没查项目状态，导致已竣工项目的成员仍能往云端传文件并打上无法删除的法律锁，制造永久孤儿文件。
- **【精准口径与锚点】**：
  - **位置**：`src/backend/app/modules/mp/evidence/service.py:64-85`（`_ensure_project_member` 仅校验 `BizProjectModel.tenant_id` 与 `is_deleted.is_(False)`，未校验 `BizProjectModel.status`）。
  - **修复与复验**：对照 `DEC-005 §三` 与 `src/backend/app/modules/tenant/project_node/service.py:321-331`，校验项目状态必须为 `ProjectStatus.IN_SUPERVISION`（`0`），非在监状态（筹备中 `2` / 已停工 `1` / 已竣工 `3`）拒绝创建上传会话（`create()` 必拦，同步评估 `put_chunk`/`complete` 边界），返回 `409`（含 `error_codes.PROJECT_WRITE_FORBIDDEN_IN_STATUS`）并补单测。

#### `[P1-03]` JPEG 文件尾字节硬校验 `\xff\xd9` 存在真机实拍误杀风险（改为尾部 64KB 窗口校验）

- **【通俗说明】**：后端校验照片真伪时，强行要求照片文件的最后两个字节必须是标准结束符 `\xff\xd9`。但现实中部分安卓/苹果手机相机或带扩展信息的合法照片在结束符后面还会跟几个填充或厂商元数据字节，直接卡死最后两字节会把工地正常拍出来的照片误拒掉。按项目负责人拍板，改为在文件尾部 64KB 范围内查找结束符，并纳入后续真机实拍测试验证。
- **【精准口径与锚点】**：
  - **位置**：`src/backend/app/modules/mp/evidence/service.py:181-185`（当前 `stream.seek(-2, os.SEEK_END)` 严判最后两字节 `== b"\xff\xd9"`）。
  - **修复与复验**：保留文件头 `b"\xff\xd8\xff"` 校验，尾部改为读取末尾最多 `65536` 字节（`stream.seek(max(0, expected_size - 65536))`）并验证 `b"\xff\xd9" in tail`（与相邻 `.pdf` 1KB 窗口校验风格一致）；补充“含尾部厂商追加字节的合法 JPEG 通过”与“无 EOI 标记伪造文件拒绝”单测，并在 `T-0010` 真机多机型实拍中实测复验。

---

### 3.3 已拍板架构衔接定案（P1，1 项 — 不阻塞本轮返修）

#### `[P1-02]` `remote_key` 格式与 `RULE-03 §6.4`（`B304` 六段路径契约）衔接定案：**采用选项 A（物理解耦）**

- **【通俗说明】**：目前文件在云端使用纯英文数字随机路径保存并上不可删法律锁，而需求文档第 6 章要求“项目编码/危大类别/阶段/日期/介质/标准文件名”六段中文目录结构。经项目负责人 **2026-12-18 正式拍板采用选项 A（物理解耦）**：云端底层物理路径继续保持纯英文/数字的不可变路径，彻底规避雨云 ROS 与微信预签名播放器的中文路径编码风险；业务元数据表保存规范 6 段中文 `B304` 逻辑归档路径，后台调阅与导出证据包严格按 `B304` 六段目录组织。此项不阻塞本轮返修，后续在 `T-0018` 选型 `ADR-004` / `T-0015` 中同步微调 `ADR-002` 与 `RULE-03 §6.3/§6.4` 说明即可。
- **【精准口径与锚点】**：`src/backend/app/modules/mp/evidence/service.py:304`（`remote_key = f"evidence/{tenant_id}/{data.project_id}/{session_uuid}{ext}"`）＋ `s3_adapter.py:158-163`（`Legal Hold=ON`）与协同仓 `RULE-03 §6.3/§6.4`（`B304`）之间确立物理/逻辑解耦契约；后续由 `T-0018`（`ADR-004`）与 `T-0015` B3 接入落地并同步 `ADR-002`/`RULE-03` 注释说明。

---

### 3.4 低优备注（P2，4 项 — 后续按 Zero-Drop 挂载至 `T-0015`）

1. **`P2-01`（临时文件与重认领兜底）**：① 承自技术自审残留：客户端不再回访的 `remote_uploading` 会话尚无自动临时文件回收任务；② `service.py:328-333` `create()` 预分配临时文件后若 `db.flush()`/`commit()` 异常，应兜底 `_unlink(temp_path)` 避免泄露；③ `remote_uploading` 租约过期重认领若远端 `head_object` 404 且复用既有本地临时文件上传，建议在 `upload_evidence` 前复核本地文件 SHA256，防止坏盘场景带着声明 SHA256 上锁固化。
2. **`P2-02`（移动端健壮性细节）**：`evidenceUpload.ts:294` 本地会话以 `projectId + fileSha` 为键却强校验 `persisted.filePath !== options.filePath`，文件若从微信临时目录迁入离线持久化沙箱路径再重传会被锁死报错；另 `L424,429` 超时恢复调用纳入 `control.send(...)` 以支持 `cancel()`。
3. **`P2-03`（配置与存储源选取收紧）**：`service.py:298` `get_active_source()` 在未设默认源时会退化选取任一启用源（虽有 Bucket `Versioning`+`ObjectLock` 强校验兜底，多桶共存时建议限定证据默认存储源）；`schema.py:16` `le=50 * 1024 * 1024` 建议直接引用 `settings.EVIDENCE_VIDEO_MAX_SIZE` 保持单源。
4. **`P2-04`（测试库盘点/重置脚本同步）**：新增 `biz_evidence_upload_session` 与 `biz_evidence_upload_chunk` 已带 `RESTRICT` 外键，后续推进测试库盘点/清理治理时按 `T-0015` 第 8 条同步扩展 `scripts/data_inventory.py` 与 `scripts/reset_test_data.py`。

---

## 四、专家本地独立实跑实录 vs 未覆盖边界清单

### 4.1 专家亲自实跑项（隔离环境 `tmp/wt-t0024 @ 37ad3f3` + `tmp/.venv`，验证后已彻底清理，双仓工作区洁净）

| 验证项 | 命令与环境 | 实测结果 |
| :--- | :--- | :--- |
| **合并安全性与空白检查** | `git merge-base --is-ancestor origin/main 37ad3f3` + `git diff --check` | **`FF_MERGE_OK`** / **`DIFF_CHECK_PASS`** |
| **技术确定性门禁** | `tmp/.venv/bin/python scripts/tech_self_check.py --base origin/main` | **`PASS (exit=0)`**（Alembic 单头 `e7f8a9b0c1d2`、B6 零漂移、Ruff 12 变更 `.py` 全绿、`vendor/` 洁净；仅提示临时 `src/backend/.venv` 软链） |
| **独立 Alembic 全链升降级往返** | 独立 SQLite（`c5d6e7f8a9b0` 依赖父表基线）执行 `upgrade d6e7f8a9b0c1` → `upgrade head` → `downgrade d6e7f8a9b0c1` → `downgrade c5d6e7f8a9b0` → `upgrade head` | **`ALEMBIC_FULL_ROUNDTRIP_PASS`**（建表、加列、删列、删表全链对称通过） |
| **后端目标测试套件** | `pytest -v tests/test_evidence_upload.py tests/test_s3_evidence_upload.py tests/test_s3_adapter_paths.py tests/test_migrations.py`（SQLite + Fake S3；x86_64 Mac 临时用预编译 `cryptography==48.0.1`） | **`27 passed in 18.74s`** |
| **中间件流式冲突实证探针** | `pytest -s tests/test_evidence_upload.py -k test_five_routes_success_envelope_and_raw_body` | **复现 `B-01`**：两次 `PUT /chunks/*` 均触发 `WARNING app.core.router_class:203 - 操作日志采集异常` |
| **移动端单测、类型与 Lint** | `src/mp-app` 下 `pnpm test`、`npx vue-tsc --noEmit`、变更 5 文件 `npx eslint` | **Vitest `19 passed (2 files, 2.12s)`**、`vue-tsc` PASS、ESLint PASS |

### 4.2 受环境与范围限制未覆盖边界清单（不得提前关停 `T-0018`）

1. **真实 MySQL 8.0 / Redis**：本机无运行中 Docker/MySQL/Redis，未实测真实 MySQL `FOR UPDATE` 行锁、时区比较、唯一约束冲突与多连接并发。
2. **真实微信开发者工具与物理真机**：未实测 `wx.getFileSystemManager().readFile(position/length)`、raw `ArrayBuffer` 传输、弱网断连与多机型 JPEG/MP4 实拍（留待 `T-0010`）。
3. **真实雨云 ROS 云端写入**：专家侧无 ROS 密钥未重跑真实云端写入，真实 ROS 20/20 联调结果采信并核对了技术提交的脱敏验证报告 [`t0018-real-ros-e2e-verification-2026-12-18.md`](../05-verification/t0018-real-ros-e2e-verification-2026-12-18.md)（测试对象清理归零、密钥未入库）。
4. **移动端全量微信构建**：本机实跑了 Vitest、`vue-tsc` 与 ESLint，未重跑 `uni build -p mp-weixin`。
5. **`T-0018` 最终定案剩余工作（2026-12-18 负责人拍板对齐）**：一期已正式豁免阿里云 OSS 对照、锁定雨云 ROS；`T-0018` 仍保持 `进行中`，须待 `T-0024` 返修合入并补齐雨云 ROS 实例级高权防删边界确认、套餐成本测算（严禁对测试对象写入真实 3/5 年不可删锁）及 `docs/03-architecture/ADR-004` 落盘后再申请关单。

---

## 五、红线合规与返修转球指令

1. **红线零越权**：`89dfedf..37ad3f3` 全部 29 个变更文件均在技术团队合法维护范围，`vendor/`、工程仓 `AGENTS.md`、`.rgignore`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/expert/` 改动数均为 **`0`**。
2. **本轮返修必清清单（转回 `技术团队`）**：请修复 **`B-01`、`B-02`、`B-03`、`P1-01`、`P1-03`** 共 5 项，补齐对应测试与验证后重新提交本分支并转回 `评审专家` 复验。
3. **后续 Zero-Drop 提示**：复验通过合入 `main` 时，已拍板之 **`P1-02`（选项 A）** 与 **`P2-01`~`P2-04`** 须按协同仓 [`task-board-protocol.md §4.5`](../../../wdgc-supervision-evidence-collab/baseline/governance/task-board-protocol.md) 完成三选一挂载（并入未关闭卡 `T-0015` / `T-0018` DoD 或显式处置）后方可关闭 `T-0024`。
