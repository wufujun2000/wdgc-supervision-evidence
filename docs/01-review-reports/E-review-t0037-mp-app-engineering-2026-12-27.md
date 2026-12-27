# `T-0037` 微信小程序正式工程化（全轨 9 页直连真接口）独立复核报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0037`**（`P0-阻塞主线`，`record_id: reczz28qPbllEhvv`，拆自未关闭预备卡 `T-0015` 移动侧 12 条） |
| 复核对象 | 工程仓分支 **`origin/feat/t0037-mp-app-engineering`**（送审 HEAD **`250386a043e6fe390e37aaa879f3163a6edc7434`** / `250386a`；实现提交 `e214412` → 自审修复 `328e137` → 复核轮报告 `250386a`；对比基线 **`origin/main@26baa0306ed95d012114d3c7a15fc6662d100577`** / `26baa03`，`merge-base = 26baa03`，`142` 个文件、`+11257 / -11518` 行，`git merge-tree` 零冲突） |
| 复核依据 | ① 飞书看板 `T-0037` DoD #1~#21（承接 `T-0015` `#9(mp侧)/#14/#31/#36/#37/#39/#41(前端侧)/#42/#43/#44(①②)/#45/#46`）；<br>② 技术团队内部两轮自审 `docs/05-verification/internal-reviews/TR-20261227-t0037-mp-app.md` 与 `TR-20261227-t0037-mp-app-2.md`（`Ready for Expert Review`）；<br>③ 协同仓权威基线（`origin/main@349dbdd`）：移动原型冻结标签 `handoff/mp-app-prototype-v1.0 @ 65919f8`、PRD 文本冻结标签 `handoff/00-prd-v3.0-master-text-v1.1 @ 3ce2779`、`DEC-005`（含 §四 / §六 `@ c909fe3`）、`RULE-01 v1.2`、`RULE-03`（`2026-12-18-adr004-v1`）、`RULE-04`（§1.3）；<br>④ 工程仓既有后端契约与代码（`src/backend/evidence_contract/{naming,schemas}.py`、`src/backend/app/modules/{mp/evidence,tenant/project,tenant/project_node,tenant/node_ext,system/auth}/`）；<br>⑤ **2026-12-27 项目负责人确认拍板口径（`Request Changes`）**。 |
| 复核方式与透明边界 | 全程严格只读，未修改任何业务代码、测试代码、脚本、迁移、配置或协同仓文件：<br>1. 逐文件审阅 `src/mp-app/` 全部 9 页、核心组件、`adapter.ts`、`api/`、`store/`、`utils/`、单测及 `scripts/seed_mp_e2e_scenario.py` 与 2 份新增后端测试，并与工程仓后端契约及协同仓冻结原型交叉对照；<br>2. 执行全量源码正则扫描（150 个 `src/mp-app/` 文件）、受保护路径零触碰校验、3 个新增 Python 文件 `ast.parse` 校验及全部 11 处 `uni.showModal` 按钮字数核验；<br>3. 在本机 Node `v26.15.1`（`--experimental-strip-types`）于 `Asia/Shanghai`、`UTC`、`America/New_York` 三时区独立实跑 `date.ts` 与 `password.ts` 断言；<br>4. 如实标注环境边界：本机无 `pnpm`、`src/mp-app/node_modules` 及 `src/backend/.venv`，未亲自重跑 `pnpm type-check`/`lint`/`test`/`build:h5`/`build:mp-weixin`、`pytest`/`ruff`/Playwright H5 走查，也未覆盖微信开发者工具、物理手机真机及真实 MySQL/ROS 端到端（详见第四节）。 |
| **最终裁定** | **`Request Changes` —— 2 Blocker（P0） / 3 High（P1） / 3 Low（P2）**<br>退回 `技术团队` 基于原分支 `feat/t0037-mp-app-engineering`（`@ 250386a`）追加增量提交返修（严禁重写历史）。**`T-0037-E-P0-01`、`T-0037-E-P0-02` 为阻塞项必须修复；建议随本轮返修一并清零 `T-0037-E-P1-01`~`03` 并顺手收口 `T-0037-E-P2-01`~`03`，补齐回归测试与自审后转回 `评审专家` 复验。** |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：小程序 9 个正式页面的整体架构、后端接口对接、提交前防呆二次确认、旧测试示范页与多余样式库清理，以及仅限测试库的一键造数脚本完成度都很高，也没有误改任何后端生产代码或协同仓文件。但在逐行核对业务红线和后台规则时，独立查出 **2 个核心业务硬伤**和 **3 个真实使用必踩的联调缺陷**：① 全库 201 个普通照片节点进入隐患整改页后被彻底隐藏了录像按钮，工地遇险没法录视频；② 要求“视频＋照片”的高危节点只需拍 1 张照片就能直接闭环，比普通节点还松；③ 隐患单据同一批次翻拍两份不同编号的通知单或暂停令时，系统会把两个编号拼在一起传给后台而直接报错拒绝；④ 联调造数脚本自己建的“企业管理员”账号点进项目时，会因无权拉取成员名单而直接卡死进不去只读工作台；⑤ 空白任务卡片会把红色“作废”按钮显示给无权作废的普通成员，点下去必报权限错。这 5 处均属于前端/适配层定向小修、验收清晰，无需改后端生产代码或已封板原型；按项目负责人 2026-12-27 确认口径退回技术团队一次性修净并补齐单测，复验通过后再合入主线。
- **【精准口径与锚点（给 Agent / 开发看）】**：复核目标 `origin/feat/t0037-mp-app-engineering @ 250386a`（相对 `origin/main @ 26baa03`，142 文件 `+11257 / -11518`，`merge-tree` 零冲突）。受保护路径（`src/backend/app/`、`src/backend/alembic/`、`src/backend/evidence_contract/`、`docs/07-contracts/`、`src/platform-web/`、`vendor/`、`AGENTS.md`）与协同仓（`349dbdd`）均 **0 改动**；检出 **2 项 Blocker/P0（`T-0037-E-P0-01`、`T-0037-E-P0-02`）**、**3 项 High/P1（`T-0037-E-P1-01`~`03`）**、**3 项 Low/P2（`T-0037-E-P2-01`~`03`）**，正式裁定 **`Request Changes`**。

---

## 二、DoD #1~#21 逐项三层交叉核验总表

| DoD 项 | 结论 | 独立核验锚点与实证 |
| :---: | :---: | :--- |
| **#1~#3 权威基线与单向红线** | **PASS** | `git diff --name-status origin/main..origin/feat/t0037-mp-app-engineering` 仅包含 `src/mp-app/**`、`scripts/seed_mp_e2e_scenario.py`、`src/backend/tests/{test_seed_mp_e2e_scenario,test_t0037_mp_app_e2e_api}.py` 与 `docs/05-verification/internal-reviews/TR-20261227-t0037-mp-app*.md`；受保护目录改动 `[]`；协同仓维持 `349dbdd` 洁净。 |
| **#4 全轨 9 页正式落地** | **PASS（附缺陷）** | 9 页主壳全部落盘且行数 128~307 行（均 `≤500` 行）：`login`(243)、`home`(174)、`tasks`(247)、`capture`(307)、`hazard`(273)、`special-evidence`(156)、`director-review`(188)、`upload-queue`(128)、`profile`(163)；0 `RoleSwitcher`/`DemoControlBar`/静态 Mock 残留。业务缺陷见 `E-P0-01`/`E-P0-02`/`E-P1-01`~`03`。 |
| **#5 登录四通道与 C4 选项 A** | **PASS** | 直连 `/system/auth/mp-password-login`、`/wx-login`、`/wx-bind`、`/wx-phone-login`；`useWxLogin.ts:59-74` 与 `wxPasswordLogin.test.ts` 核验 `wxPhoneLogin` 强传 `code` + `login_code`；`mpPasswordLogin` 每次取新 `code` 且不调 `wxBind`。 |
| **#6 `[#9 mp 侧]` 双说明解耦** | **PASS** | `adapter.ts:568-607`、`HazardRectifyView.vue:37-46, 238-247`：`rectify_note` 仅在销项提交至 `rectify-close`，不覆写 `submit_note`。 |
| **#7 `[#14]` 清理示范页 / UnoCSS / 工单统计** | **PASS** | 旧起步示范页（`pages/index`、`pages/work`、`SkeletonPage.vue`）、`uno.config.ts` 及 `useTicketStats`/`/system/ticket/stats` 均已删除；源码/锁文件运行依赖零 UnoCSS 依赖；`eslint.config.mjs` `unocss: false`；仅 `skills-lock.json:14` 留 1 条静态模板条目（见 `E-P2-03`）。 |
| **#8 `[#31]` 离线沙箱路径迁入容错** | **PASS** | `evidenceUpload.ts:325-333` 在 `projectId + fileSha + fileSize + contentType` 四项严格一致时复用原会话并更新本地路径与文件名；`evidenceUpload.test.ts:478-504` 覆盖正向迁入与 `fileSize` 冲突拒绝。 |
| **#9 `[#36]` 彻底移除真机 PoC 诊断页** | **PASS** | 全树扫描 `evidence-poc` / `buildEvidencePocSummary` / `show-menu-by-longpress` **0 命中**。 |
| **#10 `[#37]` 拍照接入 `stat` 真实字节校准** | **PASS** | `evidenceCapture.ts:82-160` 统一复用 `getWeixinFileSize()` 校准照片与视频真实字节数，报错已泛化为“证据文件”，顶部注释已刷新；`evidenceCapture.test.ts:20-71` 覆盖超限与 `fail`/`invalid` 分支。 |
| **#11 `[#39]` 提交固化前二次确认防呆** | **PASS** | `capture/index.vue:78-131`、`HazardRectifyView.vue:48-78, 109`、`SpecialCapturePopup.vue:71-90` 均配备 `uni.showModal` 二次确认；全量 11 处 `showModal` 按钮文案均 `≤4` 字（无微信真机截断/报错风险）。 |
| **#12 `[#41 前端侧]` 常规备注与隐患说明/期限独立更新** | **PASS** | 常规备注落单条证据 `B104`（`≤50` 字）；`mpSessionStore.ts:378-383, 408-425` 与 `HazardRectifyView.vue:159-182` 独立调用 `PATCH .../rectify-info`（带 `expected_lock_version`），禁止拼接覆写 `submit_note`。 |
| **#13 `[#42]` 任务卡无权短标签对齐** | **PASS（附 P2-01）** | `adapter.ts:613-720` 按向下兼容显示「需专监及以上」「仅总监可拍」「无销项权限」，未缩窄总监或原留证人权限；空白作废按钮门禁漏校见 `E-P1-03`，已销项提示见 `E-P2-01`。 |
| **#14 `[#43]` `mpLayout` 新接口优先与懒降级** | **PASS** | `mpLayout.ts:41-59` 优先判断并调用 `uni.getWindowInfo`，缺失或字段不足时才懒降级调用 `uni.getSystemInfoSync`；`mpLayout.test.ts` 覆盖新旧基础库。 |
| **#15 `[#44 前端①②]` SVG / 原生能力 / 节点来源与目录** | **PASS（附 P0-01/02）** | `src/` 扫描 `data:image/svg+xml`、原模拟相机/预览组件、原生 HTML 标签与 `backdrop-filter` 均 **0 命中**；`adapter.ts:184-253` 显式映射 `standard↔baseline`、`tenant_ext↔ext` 并强制互斥来源 ID；`TenantAPI.getNodeCatalog` 对接 `/tenant/projects/{project_id}/node-catalog`。**隐患页视频解锁缺口见 `E-P0-01`，`V` 类采集门槛见 `E-P0-02`。** |
| **#16 `[#45]` 媒体契约、4 项齐件与东八区期限适配** | **PASS（附 P1-01）** | `adapter.ts:259-562` 显式映射 `media_type↔media_kind`、`_QZ/_GZ/_HW→rectify_flag+attach_tag`（常规均 `null`、`LZ/YJ/JC` 禁写 `rectify_flag`）、`00` 非清单强制 `stage_code`、`integrity_status="tampered"` 映射阻断预览、服务端 `storage_path` 提取文件名；4 项齐件严格限定同 `project_node_id` + `status='sealed'` + `!is_deleted` + `integrity_status!=='tampered'`；`date.ts` 经三时区独立实跑 PASS。**多文号纸质单据拼接覆盖缺陷见 `E-P1-01`。** |
| **#17 `[#46]` 冻结/停工/竣工读写分离** | **PASS（附 P1-02 / P2-01）** | `pages/hazard/index.vue:47-56, 157-204` + `adapter.ts:738-787` 实现历史双说明、已固化证据与总监批注只读保留，仅关闭写操作区。**无任命权企业管理员选项目 `403` 卡死见 `E-P1-02`；已销项只读提示文案见 `E-P2-01`。** |
| **#18 `dev/test` 一键造数脚本** | **PASS（附 P1-02 联调）** | `scripts/seed_mp_e2e_scenario.py` 5 层 fail-closed（仅 `dev`、`--execute` 必带精确 `--confirm wdgc_supervision_test`、校验 `DATABASE_TYPE=="mysql"` 与 `DATABASE_NAME`、连后 `SELECT DATABASE()`、缺失「普通用户」角色在真实库抛 `SeedError`）、零触碰 Redis、全 `E2E` 前缀可回收。**所建 `e2e_mp_admin` 权限暴露出前端 `E-P1-02`。** |
| **#19~#21 静态构建、联调边界与提审流转** | **PASS（环境边界详见§4）** | 分支独立未提前合入 `main`，已落盘两轮内部自审报告；工作区零追踪 `.env*`；专家本机缺依赖未复跑部分在 §4 如实声明。 |

---

## 三、分级问题清单

### Blocker / P0（2 项，必须修复后复验）

#### 1. `[T-0037-E-P0-01]`（Blocker / P0）`P` 类节点在 `P-MP-05` 隐患整改页被彻底锁死无法录制视频
- **【通俗说明】**：215 条标准节点里有 201 条是“仅照片”节点。按已拍板规则，这类节点一旦进入隐患整改页，就必须解锁现场录像功能，否则工地遇到险情只能拍照不能录视频。现在代码把节点的普通采集模式原样传给了隐患拍照组件，导致这 201 个节点在隐患原貌、整改过程、整改完成三个环节全都没有录像按钮。
- **【精准锚点】**：
  - **位置**：`origin/feat/t0037-mp-app-engineering:src/mp-app/src/components/hazard/HazardRectifyView.vue:188, 208, 218` ＋ `src/mp-app/src/components/capture/CameraWorkbench.vue:25`。
  - **权威依据**：`DEC-005 §四 / §六.2`（解锁 `P` 类节点在隐患/险情场景下的视频录制，避免 201 条 `P` 节点遇险死锁）；协同仓冻结原型 `product/prototype/mobile/src/components/hazard/HazardRectifyView.vue:546-634` 三处均传 `:allow-video="true"`；工程仓 `src/backend/evidence_contract/naming.py:167-170` 与 `schemas.py:297-305` 已放行带 `QZ/GZ/HW` 标识的 `P` 类节点上传 `.MP4`。
  - **最小修复与复验标准**：在 `HazardRectifyView.vue:188, 208, 218` 显式解锁视频（如传 `capture-mode="V"` 或给 `CameraWorkbench.vue` 新增独立 `unlockVideo` 属性），确保 `capture_mode === 'P'` 的节点在 `P-MP-05` 的 `_QZ`、`_GZ`、`_HW` 环节均可显示并调用录像按钮；补充组件/单测断言。

#### 2. `[T-0037-E-P0-02]`（Blocker / P0）`P-MP-04` `V` 类节点提交门槛被放宽至「仅 1 张照片无视频即可闭环」
- **【通俗说明】**：标记为“视频＋照片”的高危关键节点，按规范至少要拍 4 张照片并录 1 段现场视频才能提交闭环。但现在页面校验写成了“既没视频又少于 1 张照片才拦”，导致只拍 1 张照片、1 段视频都不录就能直接永久闭环，甚至比普通照片节点（要求 2 张）还宽松。
- **【精准锚点】**：
  - **位置**：`origin/feat/t0037-mp-app-engineering:src/mp-app/src/pages/capture/index.vue:51-56`（`if (!hasVideo && photoCount < 1)`）。
  - **权威依据**：`RULE-04 §1.3`（`V` 类至少 4 张照片＋关键过程视频；`P` 类至少 2 张照片）；协同仓冻结原型 `product/prototype/mobile/src/pages/capture/index.vue:82-129`（`minPhotos = 4`、`minVideos = 1`）。
  - **最小修复与复验标准**：收紧为 `V` 类须同时满足 `photoCount >= 4` 且 `hasVideo`（`videoCount >= 1`），抽离纯校验函数并补单测覆盖 `V` 类（0 视频 4 照、1 视频 3 照、0 视频 1 照均拒；1 视频 4 照放行）与 `P` 类（1 照拒、2 照放行）。

---

### High / P1（3 项，建议本轮返修一并清零）

#### 3. `[T-0037-E-P1-01]`（High / P1）`P-MP-05` 纸质单据多文号同批固化必触发后端 `400` 拒绝
- **【通俗说明】**：在隐患页翻拍纸质单据时，如果监理在同一环节先拍了《监理通知单》、紧接着又拍了《工程暂停令》（两份不同文号），前端会把两个编号用逗号拼在一起传给后台；而后台明确规定每张纸质翻拍件只能带一个单据编号，直接导致提交失败。
- **【精准锚点】**：
  - **位置**：`HazardRectifyView.vue:69-76` 拼接 `docNos` 传入 `relatedDocNos`，`mpSessionStore.ts:402`（`params.relatedDocNos ?? d.docNo ?? ''`）及 `:285, 328` 优先级倒置覆盖了草稿自身 `d.docNo`；后端 `src/backend/app/modules/mp/evidence/media_service.py:410-413` 对 `MediaKind.PAPER` 强制 `not related_doc_nos or "," in related_doc_nos` 返 `400`。
  - **最小修复与复验标准**：`mpSessionStore.ts:285, 328, 402` 统一改为 `d.docNo || params.relatedDocNos || ''`（与 `submitNormalNode:373` 一致），并在 `PaperDocCapture.vue:28-32` 拦截单据号含英文/中文逗号；补单测覆盖 2 份不同文号纸质草稿同批提交各自携带单一 `related_doc_nos`。

#### 4. `[T-0037-E-P1-02]`（High / P1）无任命权的企业管理员（含种子账号 `e2e_mp_admin`）选项目触发 `403` 卡死在登录页
- **【通俗说明】**：企业里仅拥有“项目管理/证据导出”权限、但没有“项目任命”权限的企业管理员（也是联调造数脚本专门建的演示账号），登录后能看到项目列表，但一点进项目就会因顺手去拉“项目成员名单”报无权错误，把整页数据拉崩，卡死在登录页进不去只读工作台。
- **【精准锚点】**：
  - **位置**：`mpSessionStore.ts:200-205` 在 `Promise.all` 中无降级调用 `TenantAPI.listProjectMembers(projectId)`；后端 `src/backend/app/modules/tenant/project/service.py:567-574` 仅对 `project_member_assign` 或本项目在任成员放行成员列表；`scripts/seed_mp_e2e_scenario.py:266` 的 `e2e_mp_admin` 仅持 `project_manage` + `tenant_evidence_export`。
  - **最小修复与复验标准**：`mpSessionStore.ts:200-205` 仅对 `listProjectMembers` 的 `403` 静默降级为 `[]`（严格保留 `401 ENTERPRISE_FROZEN` 与 5xx 抛出），确保无现场任命的获权管理员可正常进入 `P-MP-02` 只读视图并展示 `ScopeGuardCard`；补前端单测及 `test_t0037_mp_app_e2e_api.py` 回归断言。

#### 5. `[T-0037-E-P1-03]`（High / P1）空白任务「作废」前端门禁偏宽，漏校创建者 `created_id` 与未固化 `draft` 媒体
- **【通俗说明】**：后台规定空白待留证任务只能由“原来添加它的那个人”或“本项目总监”作废，且只要下面挂了哪怕一条未固化的草稿照片就不能作废。目前前端没核对创建人、也没算进草稿照片，会导致普通专监/监理员在别人建的任务卡上看到红色「作废」按钮，点确认后才报错被拦。
- **【精准锚点】**：
  - **位置**：`adapter.ts:113-145, 471-505, 639-644`、`pages/tasks/index.vue:68`；后端 `src/backend/app/modules/tenant/project_node/service.py:725-778`（`actor_role != "SZ" and node.created_id != user.id` 返 `403`，`_has_linked_evidence` 含 `status.in_(("draft", "sealed"))` 返 `409`）。
  - **最小修复与复验标准**：`AdaptedNodeTask` 补映射后端已下发的 `created_id: raw.created_id`；`resolveTaskActionGuard` 将 `canVoid` 收紧为 `(projectRole === 'SZ' || (currentUserId !== null && task.created_id === currentUserId))` 且节点下未删总媒体数（`draft` + `sealed`）为 `0`；补单测覆盖非创建者 `SA`/`SP` 及含 `draft` 媒体场景。

---

### Low / P2（3 项，建议返修顺手收口）

1. **`[T-0037-E-P2-01]` 已销项隐患只读提示文案误导**：`adapter.ts:775-781` 未区分 `closed_rectified` 终态，在监项目下总监/原留证人查看已销项任务时，顶部黄条误显示「当前身份无权执行本节点隐患补拍或销项，已切换为只读视图」，建议改为「该隐患节点已销项闭环，保留只读查阅」。
2. **`[T-0037-E-P2-02]` 录像按钮时长文案与批注时间格式统一**：`CameraWorkbench.vue:116` 按钮文案写「录现场视频（≤60s）」，实际传参 `:62` 为 `RECOMMENDED_VIDEO_DURATION_SEC`（30s），建议标明「推荐30s/上限60s」或支持切换 60s；`HazardRectifyView.vue:298`、`DirectorReviewDrawer.vue:116`、`TaskDetailPopup.vue:112` 的 `created_time.slice(0, 16)` 建议统一改为 `formatDateTime`。
3. **`[T-0037-E-P2-03]` 残余静态元数据与异步错误兜底**：`src/mp-app/skills-lock.json:14` 仍留有旧模板 `"wot-ui-unocss-preset-guide"` 条目（非运行依赖），可顺手清理；`pages/tasks/index.vue:92` 与 `pages/login/index.vue:130, 142` 的异步回调建议补 `catch` 防止未捕获 Promise 拒绝。

---

## 四、本次实跑验证项与受环境限制未覆盖边界清单

### 4.1 本次专家亲自执行的独立实证项
1. **双仓状态、分支与受保护路径核验**：`git fetch --all --prune`、`merge-base = 26baa03`、`merge-tree` 零冲突、142 文件 Diff 范围及受保护目录（`src/backend/app/`、`alembic/`、`evidence_contract/`、`docs/07-contracts/`、`platform-web/`、`vendor/`、`AGENTS.md`、`.env*`）均 **0 改动**；协同仓 `349dbdd` 洁净。
2. **全量 `src/mp-app/` 静态扫描（150 个文件）**：9/9 页面行数 `128~307` 行；`evidence-poc`/`buildEvidencePocSummary`/`show-menu-by-longpress`/`useTicketStats`/`/system/ticket/stats`/`RoleSwitcher`/`DemoControlBar`/`data:image/svg+xml`/原生 HTML 标签/`backdrop-filter`/硬编码密钥与内网 IP 均为 **0 命中**；全部 11 处 `uni.showModal` 的 `confirmText`/`cancelText` 均 `≤4` 字。
3. **Python 语法与 fail-closed 审校**：3 个新增 Python 文件（`scripts/seed_mp_e2e_scenario.py`、`src/backend/tests/test_seed_mp_e2e_scenario.py`、`src/backend/tests/test_t0037_mp_app_e2e_api.py`）全部通过 `ast.parse` 与逐行守卫检查。
4. **独立多时区 Node 实跑验证**：使用本机 Node `v26.15.1`（`--experimental-strip-types`）在 **`Asia/Shanghai`、`UTC`、`America/New_York`** 三个时区实跑 `date.ts`（7 组时间格式 + `23:59:58`/`23:59:59`/`00:00:00` 超期边界 + `toCnIsoNow` 格式）与 `password.ts`（`maskMobile` / `validatePasswordComplexity` / `generateMediaGuid`），三时区全部 `NODE_CHECK_OK`。
5. **跨仓逐行契约对照**：将 `src/mp-app/` 全部 API、`adapter.ts`、`mpSessionStore.ts`、`uploadQueueStore.ts`、`evidenceCapture.ts`、`evidenceUpload.ts`、9 页与核心组件同后端 `project_node`/`project`/`node_ext`/`mp/evidence`/`system/auth`、`evidence_contract/{naming,schemas}.py` 及协同仓 `DEC-005`/`RULE-04`/`handoff/mp-app-prototype-v1.0 @ 65919f8` 逐一核验。

### 4.2 受本机环境限制未亲自复跑的边界（严禁扩大解释为专家已实跑通过）
1. 本机无 `pnpm`、`src/mp-app/node_modules` 及 `src/backend/.venv`，**未亲自复跑** `pnpm type-check` / `pnpm lint` / `pnpm test` / `pnpm build:h5` / `pnpm build:mp-weixin`、`tech_self_check.py`、`ruff`、`pytest` 及 Playwright H5 9 页走查（上述结果目前仅来自技术团队自审报告 `TR-20261227-t0037-mp-app-2.md`）。
2. **未覆盖微信开发者工具与物理手机真机**：原生相机 `uni.chooseMedia({ sourceType: ['camera'] })`、视频压缩与 `FileSystemManager.stat` 真机字节校准、原生 `uni.previewMedia`、刘海屏/胶囊避让、弱网 2MiB 断点中断杀进程与沙箱迁入续传固化闭环，以及真实企业主体 AppID 登录（`T-0015 #35`）。
3. **未覆盖真实外部基础设施**：未对真实 MySQL `wdgc_supervision_test` 执行 `seed_mp_e2e_scenario.py --execute` 或真实雨云 ROS S3 对象存储端到端联调。

---

## 五、返修复验要求

1. 请技术团队在原分支 `feat/t0037-mp-app-engineering`（基于 `250386a`）**追加增量修复提交（不重写历史）**，逐项关闭 **`T-0037-E-P0-01`、`T-0037-E-P0-02`**（必改），并建议同轮清零 **`T-0037-E-P1-01`~`03`** 与顺手收口 **`T-0037-E-P2-01`~`03`**（如选择暂缓任一 P2，须显式说明理由供后续 Zero-Drop 挂载）。
2. 补齐对应前端/后端回归单测，重跑 `python3 scripts/tech_self_check.py --base origin/main`、`src/mp-app` 的 `pnpm type-check` / `pnpm lint` / `pnpm test` / `pnpm build:h5` / `pnpm build:mp-weixin` 与相关 `pytest` 并将复跑摘要及干净会话自审报告落盘 `docs/05-verification/internal-reviews/` 后，在飞书看板将 `T-0037` 转回 `评审专家`（`待接手`）进行快速复验。
3. 严禁暂存工作区未跟踪的本地 `.env*` 文件，严禁触碰受保护后端生产代码、迁移、契约、`vendor/` 或协同仓文件。
