# `T-0037` 微信小程序正式工程化返修复验报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0037`**（`P0-阻塞主线`，`record_id: reczz28qPbllEhvv`） |
| 复验对象 | 工程仓分支 **`origin/feat/t0037-mp-app-engineering`** @ **`69181b22d878646ecf842ac589a8d60efe4f0e93`**（`69181b2`；相对首轮审阅基线 `250386a043e6fe390e37aaa879f3163a6edc7434` / `250386a` 增量 2 提交：`8aa7810814b94a02314a4733db6beb98a0bb51f2` 返修 `16` 文件 `+448 / -48` 行 ＋ `69181b2` 落盘 `docs/05-verification/internal-reviews/TR-20261227-t0037-mp-app-3.md` `+82` 行；总增量 `17` 文件 `+530 / -48` 行） |
| 对比基线 | 工程仓 **`origin/main @ 6ae10d686de6ba191066ac2cab0edd35b1fabb44`**（`6ae10d6`，`merge-base = 26baa0306ed95d012114d3c7a15fc6662d100577` / `26baa03`，`git merge-tree --write-tree` 零冲突）｜协同仓 **`origin/main @ 349dbdd`**（零改动、洁净） |
| 前序报告 | [`E-review-t0037-mp-app-engineering-2026-12-27.md`](./E-review-t0037-mp-app-engineering-2026-12-27.md)（首轮 `Request Changes`：2 P0 / 3 P1 / 3 P2） |
| 复验依据 | ① 协同仓权威基线（`DEC-005 §四/§六 @ c909fe3`、`RULE-04 §1.3`、冻结原型 `handoff/mp-app-prototype-v1.0 @ 65919f8`）；<br>② 工程仓既有后端约束（`src/backend/app/modules/mp/evidence/media_service.py:409-412`、`src/backend/app/modules/tenant/project_node/service.py`、`src/backend/app/modules/tenant/project/service.py`）；<br>③ 技术团队第 3 轮干净会话自审 `docs/05-verification/internal-reviews/TR-20261227-t0037-mp-app-3.md`（`Ready for Expert Review`）；<br>④ **2026-12-27 项目负责人确认拍板口径（`Approve with Minor Comments` 及 4 项 P2 分层处置）**。 |
| **最终裁定** | **`Approve with Minor Comments` —— 首轮 8 项问题全部 `CLOSED`；放行 `69181b2` 按 `--no-ff` 合入 `main`（无需再返工）**<br>本轮新增确认 4 项非阻塞 P2 经项目负责人当场分层处置：**保留 1 项延后 P2（`T-0037-E-R2-P2-01`）**随既有未覆盖真机/云联调边界在关单前按 Zero-Drop 挂载承接；**`T-0037-E-R2-P2-02`、`T-0037-E-R2-P2-03`、`T-0037-E-R2-P2-04` 显式裁定 `Won't Fix`（不再挂账，不再跟进）**。 |

---

## 一、白话总评（先人话）

上一轮退回的 **8 个问题（2 个阻断级 P0、3 个高优 P1、3 个低优 P2）已全部修到位**，没有改坏后端正式代码、数据库迁移、Web 端或协同仓，也没有改写历史提交，可以干净无冲突地合入主干 `main`。

具体来说：隐患整改页拍原貌、过程和完成对照时现在可以正常录视频，不会再卡死 201 个照片类节点；“视频＋照片”节点常规采集现在必须同时拍满 4 张照片加 1 段视频才能提交；同批翻拍多张不同编号的纸质单据会各自独立带自己的编号，不再拼在一起报错；没有成员任命权的企业管理员现在能安静跳过成员列表 `403`，正常进入只读工作台；空白任务作废按钮也已对齐后端，只放行总监或创建人，且节点下挂着未固化草稿时不再显示作废。

复验期间独立核实的 **4 个极轻微细节**均不影响主流程、不造成数据错误或越权。经项目负责人 2026-12-27 当场拍板：按 **`Approve with Minor Comments`** 放行 `69181b2` 以 `--no-ff` 合入 `main`，仅保留 `T-0037-E-R2-P2-01`（成员列表遇 `500`/网络异常时缺少前端提示弹窗）在关单前连同微信开发者工具/真机 8 项抽验及真实 MySQL/雨云 ROS 联调边界一并挂载承接；其余 3 项极低/零运行影响细节显式放弃（`Won't Fix`），不再挂账跟进。

---

## 二、首轮 8 项问题逐条复验闭环实证（后契约）

| 编号 | 级别 | 复验状态 | 独立核验锚点与实证（`@ 69181b2`） |
| :--- | :---: | :---: | :--- |
| `T-0037-E-P0-01` | P0 | **CLOSED** | `src/mp-app/src/adapter.ts:627-633` 新增 `canRecordVideoInWorkbench`；`CameraWorkbench.vue:15,29-35` 支持 `unlockVideo`（默认 `false`）；`HazardRectifyView.vue:189,209,219` 三处（`_QZ`/`_GZ`/`_HW`）均显式传 `unlock-video`，而常规页 `pages/capture/index.vue:158` 不传（保持常规 `P` 类禁录像、`V` 类允许）。本地 Node 6 组独立断言全通过。 |
| `T-0037-E-P0-02` | P0 | **CLOSED** | `src/mp-app/src/adapter.ts:641-658` 新增纯函数 `validateNormalCaptureDrafts`，严格校验 `V` 类须同时满足 `photoCount >= 4 && videoCount >= 1`、`P` 类 `photoCount >= 2`、常规 `B104 <= 50`；`pages/capture/index.vue:53` 直接调用该函数。本地 Node 10 组边界断言全通过。 |
| `T-0037-E-P1-01` | P1 | **CLOSED** | 独立核对后端 `src/backend/app/modules/mp/evidence/media_service.py:409-412`（`MediaKind.PAPER` 禁空及英文逗号）；`mpSessionStore.ts:293,336,410` 三处均改为 `draft.docNo \|\| params.relatedDocNos \|\| ''`；`adapter.ts:663-670` 新增 `validatePaperDocNo` 且 `PaperDocCapture.vue:30-34` 接入拦截空值与中英文逗号（`/[，,]/`）；`mpSessionStore.test.ts:56-168` 覆盖多文号独立透传。 |
| `T-0037-E-P1-02` | P1 | **CLOSED** | 独立核验 `http/adapters/alova.ts:177-178,213-231` 确在异常对象挂 `statusCode`、`error_code` 并尊重 `meta.silent`；`api/module_tenant/index.ts:186-191` 为 `listProjectMembers` 新增 `{ silent: true }`；`mpSessionStore.ts:201-207` 仅对 `status === 403 && code !== 'ENTERPRISE_FROZEN'` 降级 `[]`，保留 `401 ENTERPRISE_FROZEN`（外层置位 `enterpriseFrozen`）及 `5xx` 抛错；`pages/home/index.vue:134-139` 对无现场任命角色正确渲染 `ScopeGuardCard` 只读视图；后端 `src/backend/tests/test_t0037_mp_app_e2e_api.py:269-279,444-449` 补齐等效 `e2e_mp_admin` 断言（本地 `ast.parse` 通过）。 |
| `T-0037-E-P1-03` | P1 | **CLOSED** | `adapter.ts:144,504` 补映射 `created_id`；`resolveTaskActionGuard`（`adapter.ts:672-701`）收紧 `canVoid` 为 `SZ` 或 `created_id === currentUserId` 且 `totalLinked === 0`（`linkedEvidenceCount ?? sealedEvidenceCount`）；`pages/tasks/index.vue:66-70`、`pages/capture/index.vue:37-41`、`pages/hazard/index.vue:31-34` 均透传未删媒体总数 `nodeMedia.length`（含 `draft` ＋ `sealed`）。本地 Node 7 组断言全通过。 |
| `T-0037-E-P2-01` | P2 | **CLOSED** | `adapter.ts:801,833-839` 新增可选参数 `nodeStatus` 并在权限分支前优先判定闭环终态，`pages/hazard/index.vue:55` 透传 `task.value?.node_status ?? null`，在监项目查看 `closed_rectified` 返回 `'该隐患节点已销项闭环，保留只读查阅。'`（冻结与非在监优先提示不受影响）。 |
| `T-0037-E-P2-02` | P2 | **CLOSED** | `CameraWorkbench.vue:126` 改为「录现场视频（推荐30s/上限60s）」；`HazardRectifyView.vue:299`、`DirectorReviewDrawer.vue:117`、`TaskDetailPopup.vue:113` 均改为 `formatDateTime(...)`；全仓 `src/mp-app/src/` 扫描 `slice(0, 16)` 仅余 `TaskDetailPopup.vue:85` 截断 `sha256_hash`。 |
| `T-0037-E-P2-03` | P2 | **CLOSED** | `src/mp-app/skills-lock.json` 已移除 `wot-ui-unocss-preset-guide`（合法 JSON、仅剩 `create-wot-ui-theme` / `wot-ui-cli` / `wot-ui-v2`，零 UnoCSS）；`pages/tasks/index.vue:89-91,98-106,112-117` 与 `pages/login/index.vue:137-141,153-157` 异步回调均已补齐 `try/catch`。 |

---

## 三、本轮复验新增确认的 4 项非阻塞 P2 与负责人分层处置

> 注：本轮 4 项 P2 均与技术 R3 自审报告备注（`TR-P2-01`~`04`）一一对应；零 P0、零 P1。以下分层处置依据 **2026-12-27 项目负责人明确裁定**。

| 编号 | 级别 | 问题描述与精准锚点 | 2026-12-27 负责人处置结论 |
| :--- | :---: | :--- | :--- |
| `T-0037-E-R2-P2-01` | P2 | `mpSessionStore.ts:201` 对 `listProjectMembers` 传 `{ silent: true }` 且 `pages/login/index.vue:153-157` 仅处理 `ENTERPRISE_FROZEN`；若仅 `listProjectMembers` 返回 `500`/网络异常，虽阻断跳转并写入 `store.lastError`，但前端无 toast 提示。 | **保留为延后 P2（1 项）** —— 关单前连同微信开发者工具/物理真机 8 项抽验及真实 MySQL/雨云 ROS 联调边界一并按 Zero-Drop 挂载承接。 |
| `T-0037-E-R2-P2-02` | P2 | `adapter.ts:833-839` 将 `closed_normal` 与 `closed_rectified` 共用「该隐患节点已销项闭环，保留只读查阅。」文案（常规 UI 不引导 `closed_normal` 进入隐患页，仅直入时文案略偏差）。 | **`Won't Fix`（显式放弃）** —— 极低影响，不再挂账、不再跟进。 |
| `T-0037-E-R2-P2-03` | P2 | 前端 `canVoid` 暂无法感知未删批注记录（后端 `void_project_node` 仍权威 `409` 拦截），且 `HomeWorkbenchPanel.vue:46-54` 未透传 `linkedEvidenceCount`（经核验该组件不消费 `canVoid`，零运行影响）。 | **`Won't Fix`（显式放弃）** —— 零运行影响，不再挂账、不再跟进。 |
| `T-0037-E-R2-P2-04` | P2 | `HazardRectifyView.vue:70-75` 仍保留冗余逗号拼接 `docNos` 透传（因 `mpSessionStore.ts:293,336,410` 已优先 `draft.docNo` 且 `PaperDocCapture.vue:30-34` 禁空禁逗号，无运行时缺陷）。 | **`Won't Fix`（显式放弃）** —— 零运行影响，不再挂账、不再跟进。 |

---

## 四、历史完整性、受保护路径与合入安全核验

- **未重写历史**：`git merge-base --is-ancestor 250386a 69181b2` 返回 `0`（`HISTORY_PRESERVED_OK`）。
- **零冲突合入**：`origin/main (6ae10d6)` 与 `origin/feat/t0037-mp-app-engineering (69181b2)` 执行 `git merge-tree --write-tree` 返回 `0`（`MERGE_TREE_CLEAN`）。
- **受保护路径零改动**：`git diff --name-only origin/main..69181b2` 正则校验 `src/backend/app/`、`src/backend/alembic/`、`src/evidence_contract/`、`docs/07-contracts/`、`src/platform-web/`、`vendor/`、`AGENTS.md`、`.env*` 全部 **0 命中**（`PROTECTED_ZERO_TOUCH_OK`）。
- **协同仓零改动**：`wdgc-supervision-evidence-collab` 保持 `349dbdd`，工作区洁净。

---

## 五、本次实跑验证项与受环境限制未覆盖边界清单（诚实声明）

### 5.1 评审机亲自实跑验证项
1. Git 历史完整性、无冲突 `merge-tree`、全量 `origin/main..69181b2` 受保护路径零触碰校验及协同仓洁净校验。
2. `250386a..8aa7810` 全部 `16` 个文件逐行代码审查，并跨层核对 `alova.ts`、`HazardRectifyView.vue`、`mpSessionStore.ts`、`pages/capture/index.vue`、`HomeWorkbenchPanel.vue`、`pages/home/index.vue` 与后端 `media_service.py`。
3. `69181b2:src/mp-app/` 静态扫描：9 页行数 `128~296` 行（全部 `<= 500` 行预算：`login` 253、`home` 174、`tasks` 262、`capture` 296、`hazard` 275、`special-evidence` 156、`director-review` 188、`upload-queue` 128、`profile` 163）；`uni.showModal` 按钮文案 `0` 处超过 4 字；`skills-lock.json` JSON 校验通过且 `0` UnoCSS；`evidence-poc` `0` 命中；`slice(0, 16)` 仅余 `TaskDetailPopup.vue:85`（SHA256 截断）。
4. Python `ast.parse` 校验 `69181b2:src/backend/tests/test_t0037_mp_app_e2e_api.py` 通过（`PY_AST_OK`）。
5. 本机 Node `v26.15.1` 提取 `69181b2` 的 `adapter.ts`、`constants/enums.ts` 与 `utils/date.ts` 在临时目录独立运行 **29 项边界断言全通过**（`NODE_RC: 0`，覆盖 `E-P0-01`、`E-P0-02`、`E-P1-01`、`E-P1-03`、`E-P2-01`、`E-P2-02` 核心纯函数分支）。

### 5.2 非评审机实跑（采信范围声明）
评审机未安装 `pnpm`、`src/mp-app/node_modules`、`src/backend/.venv`、`pytest`、`ruff`。以下结果系审阅技术团队 R3 自审报告（`TR-20261227-t0037-mp-app-3.md`）与飞书留痕所得，**非评审机亲自实跑**：`tech_self_check.py --base origin/main`（退出码 `0`）、`vitest`（8 files / 53 passed）、`vue-tsc`、`eslint`、`pytest`（6/6 与合跑 91/91）及 `dist/build/mp-weixin` 静态扫描（`750,733 B / 0.716 MiB`）。

### 5.3 双方均未覆盖的边界清单
- `8aa7810` 返修后均未重跑 Playwright H5 端到端走查（仅 `e214412` 阶段跑过）。
- 均未覆盖微信开发者工具及物理微信真机 8 项抽验清单（原生相机、视频压缩与 `FileSystemManager.stat` 真机字节校准、`previewMedia`、图标视觉、刘海屏/胶囊避让、弱网 2MiB 断网续传固化、企业主体 AppID 登录 `T-0015 #35`）。
- 均未连接真实 MySQL `wdgc_supervision_test`（`--execute`）与雨云 ROS S3 对象存储执行端到端联调。

---

## 六、放行与 Zero-Drop 关单门禁提示

- **合入放行**：放行 `技术团队` 将 `origin/feat/t0037-mp-app-engineering @ 69181b2` 按 `--no-ff` 合入 `main`（合入时保持工作区未跟踪本地 `.env*` 排除在外）。
- **Zero-Drop 关单门禁**：
  `【关单门禁提示】含 1 项延后 P2（T-0037-E-R2-P2-01）及既有未覆盖真机/云联调边界，请关单前完成三选一挂载（并入未关闭卡 / 新建预备卡 / 显式放弃）`
