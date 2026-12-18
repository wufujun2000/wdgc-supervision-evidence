# `T-0024` 五项返修快速独立复验放行报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0024`**（`P1-本周必做`，关联主调研卡 **`T-0018`**） |
| 复验对象 | 工程仓分支 **`origin/feat/t0018-double-layer-upload-recheck`**（Commit **`e2557fdca035515860d05e15096c4d1c6201aec2`**，已 rebase 至 `origin/main @ c108e98`，`FF_MERGE_OK`；已验证 `37ad3f3..7d5e75f` 排除专家文件后 **0 差异**、无 rebase 夹带；本轮返修涉及 `4` 个生产代码文件、`3` 个测试文件及 `3` 份验证/内审报告） |
| 复验依据 | ① 前序独立复核报告 [`E-review-t0018-double-layer-upload-2026-12-18.md`](./E-review-t0018-double-layer-upload-2026-12-18.md)（`c108e98`）；<br>② 返修验证报告 [`t0024-remediation-verification-2026-12-18.md`](../05-verification/t0024-remediation-verification-2026-12-18.md) 与两轮技术内审 `docs/05-verification/internal-reviews/TR-20261218-t0024-expert-remediation{,-2}.md`；<br>③ 协同仓 [`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)（`c4fa290`）与 **2026-12-18 项目负责人确认放行口径**。 |
| 复验方式与透明边界 | 全程严格只读，未修改任何业务代码、测试代码或协同仓需求正文；在被 `.gitignore` 忽略的 `tmp/wt-t0024-recheck`（detached HEAD `@ e2557fd`）与 `tmp/.venv-recheck`（Python `3.12.11`）隔离环境中完成，验证完毕后已彻底清理临时环境：<br>1. 逐行审阅 `7d5e75f..e2557fd` 全部代码、测试与验证文档 Diff，并核对 rebase 零夹带（`37ad3f3..7d5e75f` 排除专家文件后 0 差异）；<br>2. 本地实跑 `scripts/tech_self_check.py --base origin/main`（退出码 `0`）、后端 4 组目标套件 **`39 passed in 22.68s`**、操作日志既有安全回归 **`4 passed, 2 deselected in 13.83s`**、`B-01` 零告警探针 **`3 passed in 6.13s`**、移动端 Vitest **`23 passed (2 files, 1.15s)`**、`npx vue-tsc --noEmit`、变更 5 文件 `npx eslint` 及 `grep -rn withResolvers`（**0 命中**）；<br>3. 如实标注环境与边界：本机为 Intel Mac（`x86_64`），`tmp/.venv-recheck` 临时用预编译 `cryptography==48.0.1` 替代无 `macosx_x86_64` wheel 的 `50.0.0`（零改仓内文件）；本轮未重跑真实 ROS 云端写操作（沿用 `t0018-real-ros-e2e-verification-2026-12-18.md` 20/20 证据，本轮未改 `s3_adapter.py` 与迁移），本机未重跑 `uni build -p mp-weixin`，亦未覆盖真实 MySQL 8.0 / Redis 与微信真机。 |
| **最终裁定** | **`Approve with Minor Comments` —— 0 Blocker / 0 新增 P1 / 5 项必清返修项（`B-01`、`B-02`、`B-03`、`P1-01`、`P1-03`）100% 实证关闭**<br>正式放行 **`origin/feat/t0018-double-layer-upload-recheck @ e2557fd`** 零冲突快进合入工程仓 `main`；剩余 **5 项延后非阻塞事项**（已拍板 `P1-02` 选项 A ＋ `P2-01`~`P2-04`）须按 Zero-Drop 关单门禁写入未关闭卡 **`T-0015` DoD**（`P1-02` 与 **`T-0018`** 双向锚定）后提请关单。 |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：技术团队这一轮返修非常扎实，上一轮指出的 3 个硬伤和 2 项顺手加固项已经全部修干净并通过专家独立复测验证：后端收 2MB 分片时操作日志不再报错，就算有人刻意改请求头重发大包也不会吃爆内存；小程序“合并并上传云端”超时拉长到与后端租约一致的 15 分钟，遇到 409 冲突、网络抖动或超时会先查询服务端状态再平稳衔接轮询，后端云端失败也正确返回 502；小程序里不兼容老旧微信基础库的语法已清零；非在监项目禁止新建或继续上传写入，同时保留了成员查询与中止旧任务的入口；照片尾字节检查也放宽到了 64KB 窗口，避免误杀真机实拍照片。目前没有任何阻塞主分支合入的问题，经项目负责人确认正式放行合入 `main`；剩余 1 项已拍板衔接项与 4 项低优优化项按 Zero-Drop 规则挂载至后续预备卡后再关闭 `T-0024`（`T-0018` 继续锁定雨云 ROS 保持 `进行中`）。
- **【精准口径与锚点（给 Agent/开发看）】**：分支 `origin/feat/t0018-double-layer-upload-recheck @ e2557fd` 在无 rebase 漂移前提下完整闭环 `c108e98` 所列 `B-01`~`B-03`、`P1-01`、`P1-03` 共 5 项返修要求，并同步封堵改 `Content-Type` 重复 `PUT` 绕过日志防线漏洞、通过 `completeOnceWithRefresh` 经 `control.send` 顺手闭环 `P2-02` 恢复请求 `cancel()` 能力。全量变更已通过 `tech_self_check`、后端 `39 passed` + 既有操作日志安全回归 `4 passed` + `B-01` 探针 `0` 告警、移动端 `vitest 23 passed` + `vue-tsc` + `eslint` 验证，无新增 P0/P1，具备零冲突快进合入 `main` 条件。

---

## 二、五项必清返修项独立核验表（5/5 PASS）

| 编号 | 复验结论 | 核验代码锚点与专家独立实证（`@ e2557fd`） |
| :--- | :---: | :--- |
| **`B-01`**<br>日志流式冲突与内存绕过 | **PASS**<br>（已关闭） | • [`src/backend/app/core/router_class.py`](../../src/backend/app/core/router_class.py#L63-L81)（`:63-81,161-228`）：`application/octet-stream` 与已消费流彻底跳过 `await request.body()`/`form()`；未消费无缓存非表单请求先校验 `Content-Length > _MAX_LOG_BODY_BYTES`（64KiB）直接 `omitted`，否则走 `_read_bounded_request_body`（最多读 `64KiB+1` 并在 `finally` 调 `stream.aclose()`），绝不回退无界 `request.body()`。<br>• **专家实跑实证**：`B-01` 零告警探针 `3 passed in 6.13s`（覆盖正常 PUT、幂等重复 PUT 与改 `Content-Type: image/jpeg` 的 128KiB 重复 PUT），`操作日志采集异常` **0 次**、`Stream consumed` **0 次**；`test_stage1_security_hardening.py` 4 项既有安全回归全绿（含 JWT/口令日志脱敏）。 |
| **`B-02`**<br>`complete()` 超时、409 契约与 5xx | **PASS**<br>（已关闭） | • [`src/mp-app/src/api/module_evidence/index.ts`](../../src/mp-app/src/api/module_evidence/index.ts#L5)（`:5,67`）：显式设置 `EVIDENCE_COMPLETE_TIMEOUT_MS = 15 * 60 * 1000`（对齐后端 15 分钟租约）。<br>• [`src/mp-app/src/utils/evidenceUpload.ts`](../../src/mp-app/src/utils/evidenceUpload.ts#L256-L275)（`:256-275,419,443`）：抽象 `completeOnceWithRefresh()`（经 `control.send` 发起，顺手实现取消恢复能力），`complete` 只发 1 次；非 409 的 4xx 直接失败，遇 `409`/网络/超时/5xx 均先 `GET` 刷新，再衔接 `done`/`remote_uploading` 轮询/`failed`。<br>• [`src/backend/app/modules/mp/evidence/service.py`](../../src/backend/app/modules/mp/evidence/service.py#L567)（`:567`）：远端固化失败改为 `RET.BAD_GATEWAY`（HTTP `502`），不再误报 `400`。新增 HTTP `502 → failed → done` 与移动端 5 组契约单测全绿。 |
| **`B-03`**<br>移除 ES2024 `Promise.withResolvers` | **PASS**<br>（已关闭） | • [`src/mp-app/src/utils/evidenceUpload.ts`](../../src/mp-app/src/utils/evidenceUpload.ts#L142-L156)（`:142-156,460-462`）与 `evidenceUpload.test.ts`（`:280-288`）均改用标准 ES6 `new Promise(...)`。<br>• **专家实跑实证**：`grep -rn "withResolvers" src/mp-app/src` **0 命中**。 |
| **`P1-01`**<br>项目生命周期状态写门禁 | **PASS**<br>（已关闭） | • [`src/backend/app/modules/mp/evidence/service.py`](../../src/backend/app/modules/mp/evidence/service.py#L66-L102)（`:66-102,253-279,316,383,446`）：`create`、`put_chunk`、`complete` 统一传入 `require_writable=True`，仅放行 `BizProjectModel.status == ProjectStatus.IN_SUPERVISION`（`0`），筹备中/已停工/已竣工一律返回 `409` + `PROJECT_WRITE_FORBIDDEN_IN_STATUS`；同时 `get` 与 `abort` 保留 `require_writable=False`，允许项目成员查询与安全终止旧会话，跨租户与非成员继续拒绝。 |
| **`P1-03`**<br>JPEG 尾 64KB 窗口校验 | **PASS**<br>（已关闭） | • [`src/backend/app/modules/mp/evidence/service.py`](../../src/backend/app/modules/mp/evidence/service.py#L195-L200)（`:195-200`）：保持 JPEG 文件头 `b"\xff\xd8\xff"` 校验，尾部改为 `tail_size = min(expected_size, 65536)` 窗口内检测 `b"\xff\xd9"`，PDF/MP4 校验未放宽；厂商追加字节、65534 字节入窗通过、65535 字节超窗及无 EOI 拒绝 4 例边界测试全绿。 |

---

## 三、Zero-Drop 延后非阻塞事项承接清单（5 项）

依据协同仓 [`task-board-protocol.md §4.5`](../../../wdgc-supervision-evidence-collab/baseline/governance/task-board-protocol.md)，以下 **5 项延后非阻塞事项** 须在合入 `main` 后、关闭 `T-0024` 前一并写入未关闭预备卡 **`T-0015` DoD**（其中 **`P1-02` 与 `T-0018` 双向锚定**）：

1. **`P1-02`（2026-12-18 项目负责人正式拍板采用选项 A：物理解耦）**：底层对象存储物理键统一保持纯 ASCII 不可变键（沿用 `evidence/{tenant_id}/{project_id}/{session_uuid}{ext}`），彻底规避雨云 ROS 与微信预签名播放器的中文路径编码风险；业务元数据表保存规范 6 段 `B304` 逻辑归档路径且导出证据包严格按 `B304` 六段目录组织；后续在 **`T-0018` `ADR-004`** 与 **`T-0015`** 中同步微调 `ADR-002` 与 `RULE-03 §6.3/§6.4` 说明。
2. **`P2-01`（临时文件与重认领兜底）**：① 客户端不再回访的 `remote_uploading` 会话尚无自动临时文件回收任务；② `service.py` `create()` 预分配临时文件后若 `db.flush()`/`commit()` 异常，兜底 `_unlink(temp_path)`；③ `remote_uploading` 租约过期重认领若远端 `head_object` 404 且复用既有本地临时文件，上传前复核本地 SHA256。
3. **`P2-02`（移动端健壮性余项）**：原恢复请求纳入 `control.send` 支持 `cancel()` 已随本轮 `completeOnceWithRefresh` 闭环；保留 `evidenceUpload.ts:294` 本地路径从临时目录迁入离线持久化沙箱路径后与 `storageKey` 冲突的容错处理。
4. **`P2-03`（存储源选取与上限同源）**：`service.py` `get_active_source()` 生产多桶共存时限定证据默认存储源；`schema.py` `file_size` 上限直接引用 `settings.EVIDENCE_VIDEO_MAX_SIZE`。
5. **`P2-04`（测试库盘点/重置脚本同步）**：新增 `biz_evidence_upload_session` 与 `biz_evidence_upload_chunk` 已带 `RESTRICT` 外键，按 `T-0015` 第 8 条同步扩展 `scripts/data_inventory.py` 与 `scripts/reset_test_data.py`。
   - *附技术内审（`TR-20261218-t0024-expert-remediation-2.md`）2 项低优备注（`TR-P3-02` ASGI 多消息流超限关闭单测、`TR-P3-03` 既有未消费表单 `request.form()` 限流），供后续迭代视需跟进。*

---

## 四、专家本地独立实跑实录 vs 未覆盖边界清单

| 验证项 | 验证主体与环境 | 实测结果与客观边界 |
| :--- | :--- | :--- |
| **合并与 rebase 零漂移校验** | **专家本地实跑** | `git merge-base --is-ancestor origin/main e2557fd` 输出 **`FF_MERGE_OK`**；`git diff --stat 37ad3f3..7d5e75f -- . ':!docs/01-review-reports/' ':!docs/99-session-handoff/expert/'` 为空（0 夹带）；`git diff --check` **`DIFF_CHECK_PASS`**。 |
| **技术确定性门禁** | **专家本地实跑**（`tmp/wt-t0024-recheck` + `tmp/.venv-recheck`） | `scripts/tech_self_check.py --base origin/main` 退出码 **`0`**（Alembic 单头 `e7f8a9b0c1d2`、B6 `--check` 零漂移、Ruff `--no-fix` 13 变更 `.py` 全绿、`vendor/` 洁净；仅提示临时 `src/backend/.venv` 软链）。 |
| **后端目标回归 + 日志安全回归 + `B-01` 探针** | **专家本地实跑**（SQLite + Fake S3；x86_64 Mac 临时预编译 `cryptography==48.0.1`） | • 4 组证据/S3/迁移套件：**`39 passed in 22.68s`**（0 failed, 0 skipped）；<br>• 既有安全回归 `test_stage1_security_hardening.py -k "s05 or s01 or log or redact or token"`：**`4 passed, 2 deselected in 13.83s`**；<br>• `B-01` 零告警探针：**`3 passed in 6.13s`**，`操作日志采集异常` **0 次**、`Stream consumed` **0 次**。 |
| **移动端单测、类型、Lint 与语法检查** | **专家本地实跑**（`tmp/wt-t0024-recheck/src/mp-app`） | Vitest **`23 passed (2 files, 1.15s)`**、`npx vue-tsc --noEmit` **PASS**、变更 5 文件 `npx eslint` **PASS**、`grep -rn "withResolvers" src/mp-app/src` **0 命中**。 |
| **未覆盖外部边界（不得提前关 `T-0018`）** | **透明边界声明** | ① 本轮未重跑真实 ROS 云端写操作（沿用 `t0018-real-ros-e2e-verification-2026-12-18.md` 20/20 证据，本轮未改 `s3_adapter.py` 与迁移）；② 本机未覆盖真实 MySQL 8.0 行锁/并发、真实 Redis、微信开发者工具与物理真机（留待 `T-0010` 含多机型 JPEG 实拍）以及 `uni build -p mp-weixin`；③ **`T-0018`（已锁定雨云 ROS、豁免阿里云对照）仍保持 `进行中`**，须待补齐实例级高权防删边界确认、套餐成本估算与 `docs/03-architecture/ADR-004` 落盘后再申请关单。 |

---

## 五、红线合规、合并安全性与转球指令

1. **红线零越权**：`origin/main...e2557fd` 全部变更均在技术团队合法维护范围，`vendor/`、工程仓 `AGENTS.md`、`.rgignore`、`docs/02-prd/`、`docs/06-collaboration/`、`docs/01-review-reports/`、`docs/04-baseline-data/_archive/` 与 `docs/99-session-handoff/expert/` 改动数均为 **`0`**；临时隔离环境清理后双仓洁净。
2. **放行与收口动作（转回 `技术团队`）**：
   - 正式放行技术团队将 **`origin/feat/t0018-double-layer-upload-recheck @ e2557fd`** 快进合入工程仓 `main` 并推送远端；
   - 同步刷新协同仓 `STATUS.md` 记录合入 Commit 与挂载凭证；
   - **【关单门禁提示】含 5 项延后 P1/P2（已拍板 `P1-02` 选项 A ＋ `P2-01`~`P2-04`），请关单前完成三选一挂载（建议合入后一并写入未关闭卡 `T-0015` DoD，并将 `P1-02` 与 `T-0018` 双向锚定 / 新建预备卡 / 显式放弃）**，随后改 `待确认关闭` 转回项目负责人。
