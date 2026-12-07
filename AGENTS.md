# AGENTS.md — 工程代码仓双仓协同与操作规则

> **特别授权留痕**：本规则由第三方专家评审经项目负责人 **2026-11-27 一次性特别授权**制定，并于 **2026-12-02 经项目负责人第二次一次性特别授权**增补 `docs/06-collaboration/` 冻结与 `docs/99-session-handoff/` 双角色会话交接隔离条款，并于 **2026-12-04 经项目负责人第三次明确授权**（由技术开发团队执行）增补 `docs/02-prd/` 历史 PRD 冻结与 `.rgignore` Agent 检索屏蔽条款，并于 **2026-12-05 经项目负责人第四次明确授权**（由技术开发团队执行）增补 `docs/01-review-reports/_archive/` 旧评审报告归档屏蔽条款，并于 **2026-12-07 经项目负责人第五次明确授权**增补第 8 条飞书多维表格跨团队任务看板协同指针。此后非经项目负责人再次明确授权，第三方专家评审不得擅自修改本文件或任何仓库规则。

---

## 一、双仓分工与访问边界

本项目实行**工程代码仓与跨团队协同仓分离**管理：

1. **本仓库（`wdgc-supervision-evidence`｜工程代码仓）**
   - **访问角色**：仅限**技术开发团队**与**第三方专家评审团队**（**产品团队不访问本仓库**）。
   - **承载内容**：后端（`src/backend/`）、平台端（`src/platform-web/`）、租户端（后续）、移动端（`src/mp-app/`）、数据库迁移、自动化测试、技术 ADR（`docs/03-architecture/`）、代码/安全专题评审报告（`docs/01-review-reports/`）及工程生成校验脚本。

2. **独立协同仓库（`wdgc-supervision-evidence-collab`｜三方协作唯一事实来源 SSOT）**
   - **仓库地址**：`git@github.com:wufujun2000/wdgc-supervision-evidence-collab.git`（本地常规同级目录 `../wdgc-supervision-evidence-collab`）。
   - **访问角色**：**产品团队、技术开发团队、第三方专家评审团队**。
   - **承载内容**：PRD 文档（`product/prd/`）、交互原型源码（`product/prototype/`）、三方多轮评审回复（`reviews/<模块>/`）、全局协作看板（`STATUS.md`）、已拍板权威业务口径与跨团队决策（`baseline/`）。

---

## 二、进入本仓库的 Agent 必须遵守的跨仓铁律

1. **需求与业务口径以协同仓为唯一真值**：
   - 技术开发或技术评审在读取最新 PRD、交互原型、业务规则与跨团队拍板结论时，**必须先同步并读取 `wdgc-supervision-evidence-collab`**，并严格遵循协同仓 `AGENTS.md` §3 的优先级（`baseline/` → `product/` → `reviews/` 最新 `open` 轮次）。
   - 本仓库 `docs/02-prd/` 下的历史版本（如 PRD v2.4）与 `docs/temp/` 下的旧离线产品交接包仅作历史留档，**不得再作为当前需求依据**。

2. **跨团队协同统一在协同仓落盘**：
   - 技术团队对产品 PRD/原型的工程可行性评估、接口/数据约束回复、业务澄清提问与看板更新，以及第三方评审向产品发布的评审结论与口径沉淀，**一律在协同仓按其 `AGENTS.md` 宪章执行**（严格遵守目录权限：严禁修改 `product/`、`reviews/` 仅只追加 `r*-tech.md` / `r*-expert.md`、遵循中文前缀 commit 与 `git pull --rebase` 规范）。

3. **废止线下文件包流转**：
   - 不再通过 `docs/temp/` 线下传包向产品团队流转需求或评审意见。

4. **本仓库既有工程与评审红线继续有效**：
   - 禁止直接修改 `vendor/`；严禁污染宿主系统环境（禁止 `apt`/`sudo`/全局装包，依赖与缓存隔离至 `tmp/` 或各自 `.venv`/`node_modules`，详见 `README.md` 与 `docs/development-environment-setup.md`）；
   - 第三方专家评审在本仓库坚持只读审查、不擅改业务实现代码；**未经项目负责人再次明确授权，不得修改本文件或仓库规则**。

5. **工程仓历史协作目录冻结与双角色会话交接隔离**：
   - `docs/06-collaboration/` 自 **2026-12-02** 起正式**冻结为只读历史归档**（严禁新增任何文件，特别是停更 `work-orders-2026-11-19.md`）；跨团队协同/看板统一走独立协同仓，技术长篇验证与送审证据放入 `docs/05-verification/`，第三方代码/安全/架构评审与复验报告保留在 `docs/01-review-reports/`。
   - `docs/99-session-handoff/` 仅作**非权威跨会话导读指针**（严禁作为需求、架构、业务口径或评审裁定依据），严格遵守 [`docs/99-session-handoff/README.md`](./docs/99-session-handoff/README.md) 的 5 条硬约束（避让协同仓 `handoff/` Tag 命名、单文件覆写 `CURRENT.md`、1 页指针式瘦身、公开脱敏纪律）；**技术开发团队仅读写 `docs/99-session-handoff/tech/`，第三方专家评审仅读写 `docs/99-session-handoff/expert/`，双方互不修改且日常全仓检索与开工加载时不读取对方目录**。

6. **工程仓历史 PRD 目录冻结与 Agent 检索屏蔽**：
   - `docs/02-prd/`（PRD v1.0～v2.4，含 347 节点 / 12 类等旧口径）自 **2026-12-04** 起正式**冻结为只读历史归档**：严禁新增或修改该目录文件；**严禁将协同仓 PRD（含 3.0 及后续版本）复制或同步至本仓库任何目录**；工程仓消费协同仓定稿版本时，仅在 ADR、提交记录或验证报告中记录所消费的协同仓 `handoff/<模块名>-v<版本号>` Tag 或 commit hash。
   - 所有 Agent 在日常开发与评审中**默认禁止扫描、读取 `docs/02-prd/`**（仅当人类明确指定做历史溯源时例外）；该目录已由仓库根目录 [`.rgignore`](./.rgignore) 屏蔽检索，**未经项目负责人授权不得移除该屏蔽**。冻结说明与现行真值分流见 [`docs/02-prd/README.md`](./docs/02-prd/README.md)。

7. **旧 PRD 时期评审报告归档与 Agent 检索屏蔽**：
   - `docs/01-review-reports/_archive/` 存放 PRD v1.0～v2.5 时期 10 份已作废的旧评审报告（2026-12-05 经项目负责人与专家沟通确认，由技术团队统一 `git mv` 归档，原文未改），自归档起**冻结为只读历史归档**：严禁新增、修改或移出该目录文件；新的工程仓评审与复验报告由第三方专家评审写在 `docs/01-review-reports/` 根层（`E-review-<主题>-YYYY-MM-DD.md`）。
   - 所有 Agent 在日常开发与评审中**默认禁止扫描、读取 `docs/01-review-reports/_archive/`**（仅当人类明确指定做历史溯源时例外）；该目录已由仓库根目录 [`.rgignore`](./.rgignore) 屏蔽检索，**未经项目负责人授权不得移除该屏蔽**。现行报告索引、旧路径映射与双仓评审分界见 [`docs/01-review-reports/README.md`](./docs/01-review-reports/README.md)。

8. **跨团队任务看板（飞书多维表格）协同指针**：
   - 跨团队任务派发、接球、进度回填与关单统一采用飞书多维表格动态调度台，完整协议、字段枚举与流转铁律以协同仓 `AGENTS.md` 第 8 节为准。
   - **非敏感看板坐标**：`app_token: NXPmwH8t4iiMyjkgCPOclmG0njf`、`table_id: tblGw76nydMg7tTv`（`跨团队任务看板`，页面链接 `https://my.feishu.cn/wiki/NXPmwH8t4iiMyjkgCPOclmG0njf`），确保在 Ubuntu 开发机仅打开本工程仓时，**技术开发团队（`技术团队`）**与**第三方专家评审团队（`评审专家`）**亦可直达查单。
   - 工程开发或独立评审完成后，若关联看板任务，须在对应卡片的 `最新进展与产出凭证` 追加关联文件路径与 Commit Hash 并按规范转球。
   - 飞书自建应用 `App ID / App Secret` 仅存放于各设备用户主目录全局 MCP 配置（如 `~/.gemini/config/mcp_config.json`、`~/.omp/agent/mcp.json`），**严禁写入本仓库或项目目录内 `.omp/mcp.json`**。
