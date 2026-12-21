# `T-0010` 微信小程序双端真机联调独立复核报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0010`**（`P0-阻塞主线`，衍生联动 **`T-0015`**、**`T-0022`**、**`T-0028`**、**`T-0029`**、**`T-0030`**） |
| 复核对象 | 工程仓 `main` 区间 **`8d29bf2..794da0b074b929c7563d1c5cb170c43dacd475b4`**（含 `77194fe8e4602ffdaf91d4d3f08cb54a70c73135` 与 `794da0b074b929c7563d1c5cb170c43dacd475b4` 共 `2` 个提交、`27` 个变更文件） |
| 复核依据 | ① 飞书看板 `T-0010` DoD #1~#4（含 2026-12-20 测试号“两步走”口径）；<br>② 最终实测报告 [`t0010-device-poc-verification-2026-12-21.md`](../05-verification/t0010-device-poc-verification-2026-12-21.md) 与预检报告 [`t0010-device-poc-preflight-2026-12-20.md`](../05-verification/t0010-device-poc-preflight-2026-12-20.md)；<br>③ 内部聚焦复审 [`TR-20261221-t0010-device-poc.md`](../05-verification/internal-reviews/TR-20261221-t0010-device-poc.md) 与 [`TR-20261221-t0010-device-poc-2.md`](../05-verification/internal-reviews/TR-20261221-t0010-device-poc-2.md)；<br>④ **2026-12-21 项目负责人拍板确认口径**。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、测试代码或协同仓文件（本轮与另一会话并行评审的 `T-0027` 严格隔离）：<br>1. 逐行审阅 `8d29bf2..794da0b` 全部 `src/` 代码、测试与验证报告 Diff；<br>2. 实跑 `python3 scripts/tech_self_check.py --base 8d29bf2`（洁净度与 `vendor/` 零改动均 `PASS`），并执行静态 AST / Alembic 单头 / 报告算术 / 用例清点 / 敏感信息与规范扫描；<br>3. 如实标注环境边界：本机无 `src/backend/.venv`（缺 `pytest`/`alembic`/`pydantic`/`ruff`）与 `src/mp-app/node_modules`（缺 `vitest`/`vue-tsc`/`eslint`/`pnpm`），无 MySQL/Redis/微信开发者工具/物理真机/ROS 凭据；自动化单测与构建结果采信技术团队 `77194fe`/`794da0b` 及内审实跑留痕，双端真机操作采信项目负责人现场执行实证。 |
| **最终裁定** | **`Approve with Minor Comments` —— 0 Blocker / 1 P1 / 3 P2**<br>同意按 Zero-Drop 挂载遗留项（`E-P1-01`、`E-P2-01`、`E-P2-02` 并入 **`T-0015`** DoD，`E-P2-03` 确认留痕不返工）并将真机实测参数反哺 **`T-0022`** 后验收关闭 **`T-0010`**。 |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：技术团队把安卓和苹果（iPadOS）两台真机的拍照录像、视频压缩、雨云双层分片直传、弱网断点续传和微信测试号绑定登录全部跑通了，还顺手揪出并修掉了三个真机才会暴露的实际问题：微信内部数据格式导致算校验码报错、普通成员看不到管理员新建的云存储源、压缩视频体积近似值不准导致读取越界。权限隔离、敏感信息脱敏和诚实边界都守得很稳，没有阻断结案的硬伤。唯一要提前卡住的是：本次用于真机测试的「真机证据 PoC」页面目前直接挂在工作台里、没有开发开关保护，正式上线发版前必须彻底拆除，防止被普通用户绕过监理流程直接往云盘写不可删除文件；同时把本次实测参数同步反哺给正在画小程序原型的产品团队。
- **【精准口径与锚点（给 Agent / 开发看）】**：工程仓 `main` `8d29bf2..794da0b`（提交 `77194fe`、`794da0b`）完整闭环 `T-0010` DoD #1/#2/#4 必测范围。核心修复（`StorageNodeService.get_active_source_for_evidence()`、`/mp-password-login` 分流、`new Uint8Array(...)` 跨构造器哈希适配、`FileSystemManager.stat` 真实字节 fail-closed）经三层跨检无 P0 阻塞。顺延项与衍生项按 Zero-Drop 落位：企业认证小程序手机号一键登录及隐私/定位审核保留在 **`T-0015 #35`**，ROS 生产凭证分权保留在 **`T-0028`**，dev 自动迁移漂移由 **`T-0030`**（`P1`）转球技术团队收敛，脚手架工单统计 403（**`T-0029`**）按负责人拍板并入 **`T-0015 #14`** 随起步页替换一并移除并关闭。

---

## 二、核心高风险项独立核验表（5/5 PASS）

| 核验维度 | 结论 | 独立核验代码锚点与实证 |
| :--- | :---: | :--- |
| **1. 共享存储源读取与多租户 / CRUD 边界** | **PASS** | • [`src/backend/app/modules/task/storage/node/model.py`](../../src/backend/app/modules/task/storage/node/model.py) 确认 `task_storage_node` 为平台级全局配置表（无 `tenant_id`），原普通成员失败根因确为 `UserMixin` 触发管理端 `DataScope`（`created_id == 当前成员`）；<br>• 新增 `StorageNodeService.get_active_source_for_evidence()`（[`service.py`](../../src/backend/app/modules/task/storage/node/service.py#L210-L236)）全仓仅被 [`mp/evidence/service.py`](../../src/backend/app/modules/mp/evidence/service.py#L325)（创建会话）和 `:529`（按会话既有 `storage_node_id` 固化）两处内部调用，管理 CRUD 仍走原 `get_active_source()` 未放宽；<br>• [`mp/evidence/controller.py`](../../src/backend/app/modules/mp/evidence/controller.py) 全部 5 个接口（`:27,39,50,64,74`）均强制 `Depends(require_mp_channel)`。 |
| **2. 小程序专用账密登录分流与不误绑** | **PASS** | • [`login/index.vue`](../../src/mp-app/src/pages/login/index.vue#L176-L206)、[`useWxLogin.ts`](../../src/mp-app/src/composables/useWxLogin.ts#L101-L113) 与 [`auth/controller.py`](../../src/backend/app/modules/system/auth/controller.py#L206-L222) 参数契约完全对齐：`MP-WEIXIN` 跳过滑块验证码、每次经 `uni.login` 获取新 `code` 调用 `POST /system/auth/mp-password-login`，不触发 `wxBind`；非微信端仍走通用 `/login`。 |
| **3. 跨构造器哈希、`stat` 真实尺寸与旧基础库兼容** | **PASS** | • [`evidenceUpload.ts`](../../src/mp-app/src/utils/evidenceUpload.ts#L205) 与 `:381` 仅以 `new Uint8Array(...)` 视图适配 `js-sha256`，原始上传 `ArrayBuffer` 字节未变；<br>• [`evidenceCapture.ts`](../../src/mp-app/src/utils/evidenceCapture.ts#L197-L336) 对 `wx.getFileSystemManager().stat` 失败/数组 `stats`/非安全整数/非正数严格 fail-closed，并通过 `:318,331` `.catch(reject)` 透传拒绝；<br>• 静态扫描 `src/mp-app/src` 及变更 Diff：可执行 `Promise.withResolvers` **0 命中**、禁相册 `sourceType: ['album']` **0 命中**。 |
| **4. 脱敏、洁净度与 `T-0030` 迁移隔离** | **PASS** | • `buildEvidencePocSummary()` 白名单字段严格剔除本地路径、经纬度、会话 ID 与原始异常；全 Diff 扫描微信 AppID 字面量、长十六进制密钥、Tailscale `100.64/10` IP 均为 **0 命中**；新增 `evidence-poc/index.vue` 零 UnoCSS 类名；<br>• 静态 AST 解析全部 17 份 Alembic 迁移：工程仓 `main@794da0b` 保持严格单头 `e7f8a9b0c1d2`（无 dev 自动生成的 `ac457d125bd7` 混入）；对照 [`d6e7f8a9b0c1.py`](../../src/backend/app/alembic/versions/2026_12_18_0000_d6e7f8a9b0c1.py) 与 [`base_model.py`](../../src/backend/app/core/base_model.py)，漂移高度可能源于匿名外键与 `NAMING_CONVENTION` / 列注释渲染差异，交 **`T-0030`** 专项查清收敛合理。 |
| **5. 实测报告算术与证据分界** | **PASS** | • 独立复算报告 §3.2 全部 6 组真机样本的 MiB 与压缩率（Android 照片 `0.08 MiB`、Android 30s `2.14 MiB / 100.00%`、Android 60s 弱网 `4.33 MiB`、iOS 照片 `0.28 MiB`、iOS 30s `3.03 → 2.91 MiB / 96.27%`、iOS 60s `6.09 → 5.88 MiB / 96.49%`）全部精确吻合；<br>• 明确未宣称真机复现 `409`（由确定性单测覆盖）、未补造缺失原片的压缩率、未越界宣称 **`T-0028`**（生产凭证隔离）或 **`T-0015 #35`**（企业认证手机号一键登录）闭环。 |

---

## 三、分级遗留问题与项目负责人已确认 Zero-Drop 处置（1 P1 / 3 P2）

### 1. `[E-P1-01]`（Minor / P1）真机 PoC 诊断页缺少环境门禁与上线前下线清退
- **【通俗说明】** 这次用于真机实测的「真机证据 PoC」页面目前直接挂在微信小程序工作台菜单里，没有任何“仅开发调试可见”的开关保护。如果正式发版时忘了删掉，普通登录用户就能自己填项目号，绕开监理节点和审核流程直接往雨云合规桶里写不可删除的孤儿文件；而且页面照片预览开了长按保存/转发菜单，正式采证界面绝不能保留。
- **【精准锚点】** [`work/index.vue`](../../src/mp-app/src/pages/work/index.vue#L53-L55)、[`pages.json`](../../src/mp-app/src/pages.json#L138-L145)、[`uni-pages.d.ts`](../../src/mp-app/src/uni-pages.d.ts#L14) 与 [`evidence-poc/index.vue`](../../src/mp-app/src/subPages/evidence-poc/index.vue#L279)（含 `show-menu-by-longpress`）仅用 `#ifdef MP-WEIXIN` 控制，无 `import.meta.env.DEV` / 独立开关门禁，且此前未在 `T-0015` 登记下线。
- **【已确认处置（Zero-Drop）】** **挂载至 `T-0015` DoD 第 36 条，并与第 14 条起步页替换收口联动**：在消费 `T-0022` 冻结原型进入正式 B4/B5 开发及正式发版前，彻底移除 `subPages/evidence-poc/`、对应路由/工作台入口及 `buildEvidencePocSummary` 诊断代码（或仅在受控开发构建启用，生产包 0 残留）。

### 2. `[E-P2-01]`（P2）共享存储源无默认源时退化为任一启用源，且 `T-0015 #32` 锚点需刷新
- **【通俗说明】** 后台找云存储桶的新逻辑如果没找到“默认桶”，还是会随便挑一个启用中的存储源顶上；将来如果同时配了普通文件桶和合规证据桶，可能传错桶。而且预备清单旧条款写的还是老函数名，需要同步改指向新函数避免漏改。
- **【精准锚点】** [`storage/node/service.py`](../../src/backend/app/modules/task/storage/node/service.py#L233) 退化查询 `select(StorageNodeModel).where(*enabled)` 未限定 `protocol == 's3'` 与确定排序；`T-0015` DoD 第 32 条（`T-0024-P2-03`）原锚定 `get_active_source()`。
- **【已确认处置（Zero-Drop）】** **并入并刷新 `T-0015` DoD 第 32 条锚点**指向 `StorageNodeService.get_active_source_for_evidence()`，要求生产多桶共存前取消无条件退化、限定证据专用默认 S3 存储源。

### 3. `[E-P2-02]`（P2）拍照采集未同步接入 `stat` 真实字节校准及注释微滞后
- **【通俗说明】** 拍视频已经改成读取微信底层真实文件大小，彻底避免了读取越界；但拍照片还是直接信系统回调里给的大小，遇到个别机型回调不准仍有隐患；同时文件头说明还留着“待实机验证”的旧注释。
- **【精准锚点】** [`evidenceCapture.ts`](../../src/mp-app/src/utils/evidenceCapture.ts#L146-L195) `capturePhotoFromCamera()` 直接消费 `item.size ?? 0`，未参照 `:287` 调用 `getWeixinFileSize()`；`:209/:214` 报错文案仍写“视频”；`:10-11` 注释仍写“真机 readFile 分片读取与 raw ArrayBuffer 请求仍需实机验证”。
- **【已确认处置（Zero-Drop）】** **挂载至 `T-0015` DoD 第 37 条**，在 B4/B5 正式工程化时统一让照片采集接入 `getWeixinFileSize()`、泛化报错文案为“证据文件”并刷新注释。

### 4. `[E-P2-03]`（P2）最终实测报告中移动端用例数笔误（`31` vs `33`）
- **【通俗说明】** 技术团队在自审后按建议又补了 2 条异常分支测试，实际已经是 33 条通过，但最终实测报告正文里两处还留着补测前的“31 条”数字，不影响真机结论。
- **【精准锚点】** [`t0010-device-poc-verification-2026-12-21.md`](../05-verification/t0010-device-poc-verification-2026-12-21.md#L66) 与 `:82` 写 `31 passed / 5 files`；源码 `src/mp-app/src/utils/__tests__/` 实际清点为 **33 条**（`6+2+1+22+2`），与 [`TR-20261221-t0010-device-poc-2.md`](../05-verification/internal-reviews/TR-20261221-t0010-device-poc-2.md#L58) 及 `794da0b` 提交说明一致。
- **【已确认处置（Zero-Drop）】** **经项目负责人 2026-12-21 显式裁定留痕知悉、不返工（Won't Fix）**。

---

## 四、专家独立核验实录 vs 受环境限制未覆盖边界

| 验证项 | 验证主体与方式 | 结果与客观边界 |
| :--- | :--- | :--- |
| **`8d29bf2..794da0b` 源码/测试/文档三层跨检** | **专家亲自执行** | 全部 27 个变更文件范围合规，核心 5 维核验 **5/5 PASS**，检出 1 P1 / 3 P2。 |
| **`scripts/tech_self_check.py --base 8d29bf2`** | **专家亲自实跑** | `vendor_zero_touch` **PASS**、`sensitive_forbidden_and_cleanliness` **PASS**；其余 3 项因本机无 `.venv` 缺失工具链未能执行（见下）。 |
| **只读静态脚本核验** | **专家亲自实跑** | 17 份 Alembic 迁移 DAG 单头 `e7f8a9b0c1d2`；3 个变更 Python 文件 AST 全合法；6 组样本 MiB 与压缩比 100% 复算一致；5 个前端测试文件清点 33 用例；AppID/密钥/Tailscale IP/可执行 `withResolvers`/`album`/PoC UnoCSS 全 **0 命中**。 |
| **后端 pytest / 移动端 vitest / vue-tsc / eslint / build / Ruff / Alembic 运行时** | **受本机环境限制未复跑** | 本机无 `src/backend/.venv` 与 `src/mp-app/node_modules`，无 `uv`/`pnpm`/`ruff`/`pytest`。采信技术团队 `77194fe`/`794da0b` 及内审报告留痕（前端 33 passed、后端 26 passed、`tech_self_check` exit 0）。 |
| **物理真机 / 真实 ROS / 外部未闭环边界** | **诚实边界声明** | 双端真机操作采信项目负责人现场执行实证；物理真机未复现 `409`（由确定性单测覆盖）；**`T-0028`**（ROS 生产凭证隔离与受控解锁）、**`T-0015 #35`**（企业认证小程序手机号一键登录及隐私/定位审核）与 **`T-0030`**（dev 自动迁移漂移收敛）保持未闭环。 |

---

## 五、红线合规、产品反哺与衍生卡联动处置

1. **红线零越权**：`8d29bf2..794da0b` 未触碰 `vendor/`、`AGENTS.md`、`.rgignore`、历史冻结目录与专家交接区；本报告仅写入工程仓专家白名单路径，未修改协同仓（与并行评审 `T-0027` 的会话严格隔离）。
2. **`T-0022`（移动端原型）参数反哺**：同步将实测建议追记至 `T-0022`——客户端分片保持 `2MiB`、后端 S3 至少 `5MiB`、录像默认优先 **`30s`**（`60s` 仅作上限档位，压缩后实测 30s 约 `2.14～2.91MiB`、60s 约 `4.33～5.88MiB`）、`compressVideo` 暂保留 `medium` 并展示真实压缩比、文件长度以微信 `stat` 真实字节为准。
3. **衍生卡处置（2026-12-21 项目负责人拍板）**：
   - **`T-0030`（P1 迁移漂移）**：转球 **`技术团队`** 尽快查清 `ac457d125bd7` 与现有模型/迁移漂移原因并收敛送独立复核；
   - **`T-0029`（P2 工单统计 403）**：危大工程一期无工单业务，该调用来自 FastapiAdmin 脚手架起步示范页，不单独开发修复；已按 Zero-Drop 并入 **`T-0015` DoD 第 14 条**（替换起步页时同步移除 `useTicketStats` / `GET /system/ticket/stats` 调用）并关闭。
4. **`T-0010` 结案**：完成上述 `T-0015`（#14/#32/#36/#37）挂载、`T-0022` 反哺与衍生卡处置后，按项目负责人授权正式关闭 **`T-0010`**。
