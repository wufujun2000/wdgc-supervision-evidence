# 双环境配置结构设计

| 项目 | 内容 |
| :--- | :--- |
| 状态 | **结构设计完成；生产配置实例尚未创建** |
| 编制日期 | 2026-11-29（2026-12-02 适配 `main` `2a6fb39`） |
| 适用环境 | 开发测试（`dev`）与未来生产（`prod`） |
| 适用范围 | 后端、MySQL、Redis、开发测试 compose、前端公开构建配置及秘密注入边界 |
| 上位规范 | `docs/03-architecture/environment-isolation-and-production-initialization.md` |

## 1. 设计目标

本设计在不改变现有运行环境的前提下，明确以下问题：

1. 开发测试与生产分别由哪些配置来源驱动；
2. 哪些文件可以进入 Git，哪些秘密只能留在本地或部署平台；
3. MySQL、Redis、后端和前端配置如何按环境隔离；
4. compose、后端启动和验收如何使用同一套约定；
5. 从当前开发测试结构演进到生产结构时，哪些事项仍需单独拍板和实施。

本设计不创建 `.env.prod`、生产 compose、生产账号或生产凭证，不改变当前服务，也不决定生产部署平台、对象存储或 Redis 最终拓扑。

## 2. 核心决策

1. **沿用现有 Settings 加载机制**，不新增并行配置框架。
2. **开发测试以本地 `.env.dev` 为实际配置来源**，该文件被 Git 忽略。
3. **生产以部署平台注入的进程环境变量为正式配置来源**；现有加载器支持的 `.env.prod` 只作为无法使用秘密注入时的本地兜底，当前不创建。
4. **Git 只保存无秘密模板、配置结构、变量引用和文档**，不保存可用密码、Token、私钥或真实生产连接信息。
5. **开发测试 compose 显式读取 `.env.dev`**，但 compose 的 `--env-file` 与后端进程的 Settings 加载是两个独立过程，不得误认为执行一次就同时覆盖两者。
6. **MySQL 和 Redis 使用既定命名/编号**，生产账号与凭证必须独立，不能通过复制开发测试配置得到生产配置。
7. **前端只保存公开构建参数**，任何会被打包进浏览器或小程序产物的值都不得被视为秘密。

## 3. 目标文件与职责

| 路径 / 配置来源 | Git 边界 | 开发测试职责 | 生产职责 |
| :--- | :--- | :--- | :--- |
| `src/backend/env/.env.example` | 跟踪；只允许无秘密模板 | 提供变量清单和安全占位说明 | 同样作为生产变量清单，不包含真实生产值 |
| `src/backend/env/.env.dev` | 已由 `/src/backend/env/.env.*` 忽略 | 当前实际开发测试配置与秘密 | 不得复制到生产 |
| `src/backend/env/.env.prod` | 已被同一规则忽略；**当前不创建** | 无 | 仅在无法使用部署平台秘密注入时作为本地兜底；使用也须限制权限并禁止提交 |
| 部署平台进程环境变量 | 不进入仓库 | 可用于本地覆盖同名配置 | **生产正式配置来源** |
| `deploy/dev/docker-compose.yml` | 跟踪 | 开发测试 MySQL、Redis、Nginx 与变量引用 | 不作为生产部署文件 |
| 未来 `deploy/prod/` | 待评审后建立 | 无 | 生产部署清单、无秘密模板或秘密引用；当前不存在 |
| `docs/03-architecture/environment-isolation-and-production-initialization.md` | 跟踪 | 数据晋升、禁止事项和生产初始化上位规范 | 同左 |
| 本文档 | 跟踪 | 双环境配置结构约定 | 同左 |

当前 `.gitignore` 已满足后端环境文件边界：忽略 `/src/backend/env/.env.*`，仅例外跟踪 `.env.example`。无需为 `.env.prod` 新增忽略规则。

## 4. 配置加载与启动语义

### 4.1 后端加载顺序

`src/backend/main.py run --env=<dev|prod>` 在导入 Settings 前设置 `ENVIRONMENT`，随后：

1. `get_settings()` 选择 `src/backend/env/.env.<环境>`；
2. Pydantic Settings 读取同名进程环境变量；
3. 进程环境变量覆盖同名环境文件值；
4. 未提供的字段使用 `Settings` 中的默认值；
5. `get_settings()` 使用 `lru_cache(maxsize=1)`，配置在进程内缓存，修改文件或注入值后必须重启进程才能生效。

因此：

- `dev` 的正式文件为 `.env.dev`；
- `prod` 的加载路径为 `.env.prod`，但该文件可以不存在，生产应由部署平台直接注入进程环境变量；
- 进程环境变量具有更高优先级，可用于生产秘密注入和受控覆盖；
- 不得依赖 Uvicorn reload 热加载秘密或环境编号。

### 4.2 启动命令形式

开发测试：

```bash
cd src/backend
.venv/bin/python main.py run --env=dev
```

未来生产（仅表示命令形式，不构成执行授权）：

```bash
cd src/backend
.venv/bin/python main.py run --env=prod
```

生产执行前，部署平台必须已注入全部必要配置和秘密；不得通过复制 `.env.dev` 来凑齐生产配置。

### 4.3 Compose 与后端进程的区别

开发测试 compose：

```bash
docker compose --env-file src/backend/env/.env.dev -f deploy/dev/docker-compose.yml config --quiet
```

`--env-file` 在这里用于 **Compose 文件中的变量替换**，例如 `MYSQL_PASSWORD: "${DATABASE_PASSWORD:?...}"`。它不会自动把全部变量注入宿主机上的后端 Python 进程；后端仍由 Settings 自己加载 `.env.dev`。

如果未来后端也容器化，必须在部署清单中显式配置进程环境或秘密映射，不能只依赖 Compose 顶层的 `--env-file`。

## 5. 环境固定值与差异值

| 配置项 | 开发测试 | 未来生产 | 是否可入库 |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` | `dev` | `prod` | 是，非秘密 |
| `DATABASE_TYPE` | `mysql` | `mysql` | 是 |
| `DATABASE_NAME` | `wdgc_supervision_test` | `wdgc_supervision` | 是，属于命名约定 |
| `DATABASE_HOST` / `DATABASE_PORT` | 当前开发测试实例与端口 | 独立生产实例地址与端口 | 开发非秘密值可入库；真实生产地址不得写入本文档或协同仓 |
| `DATABASE_USER` | 当前开发测试应用账号 | 独立生产应用账号 | 账号名可设计，真实生产账号秘密管理方式另行评审 |
| `DATABASE_PASSWORD` | 本地 `.env.dev` 秘密 | 部署平台秘密注入 | **否，任何环境都不得提交真实值** |
| `REDIS_DB_NAME` | `2` | `1` | 是，属于编号约定 |
| `REDIS_HOST` / `REDIS_PORT` | 当前开发测试实例与端口 | 由生产 Redis 拓扑决定 | 真实生产地址不得写入本文档或协同仓 |
| `REDIS_USER` / `REDIS_PASSWORD` | 当前本地配置 | 独立生产账号与秘密 | 密码不得提交；生产拓扑与最小权限另行评审 |
| `DEBUG` | 按开发调试需要 | 必须为 `false` | 是 |
| `SERVER_HOST` / `SERVER_PORT` | 当前回环监听与开发端口 | 按生产网络评审配置 | 结构可入库，真实生产地址另行管理 |
| `WORKERS` | 当前开发值 | 按容量与调度器部署评审配置 | 是，非秘密 |

生产 Redis 是否使用独立实例仍未拍板。DB 1 当前含历史测试键，仅表示编号预留，不得直接作为生产初始化结果。

## 6. 后端变量分类矩阵

以下矩阵盘点 `Settings` 当前定义的配置域。变量名是事实来源；本设计不读取或记录任何环境文件中的实际值。

### 6.1 服务、文档与日志

| 变量 | 秘密属性 | 环境策略 |
| :--- | :--- | :--- |
| `SERVER_HOST`、`SERVER_PORT`、`WORKERS`、`TRUSTED_PROXY_HOPS` | 非秘密，但影响网络边界 | 生产按反向代理和容量评审显式配置 |
| `DEBUG`、`LOGGER_LEVEL` | 非秘密 | 生产关闭 DEBUG；日志不得记录秘密 |
| `TITLE`、`VERSION`、`DESCRIPTION`、`SUMMARY` | 非秘密 | 可共享版本化默认值 |
| `DOCS_URL`、`REDOC_URL`、`WEB_URL`、`ROOT_PATH` | 非秘密，影响公开路由 | 按端点和部署路径分环境配置 |
| `STATIC_URL`、`SWAGGER_CSS_URL`、`SWAGGER_JS_URL`、`REDOC_JS_URL`、`FAVICON_URL` | 非秘密 | 使用受控静态资源地址，不引用不受控演示环境 |

### 6.2 安全、会话与访问控制

| 变量 | 秘密属性 | 环境策略 |
| :--- | :--- | :--- |
| `SECRET_KEY` | **秘密** | 两环境独立生成和注入，禁止共享或提交 |
| `ALGORITHM`、`TOKEN_TYPE` | 非秘密 | 采用受控统一配置 |
| `ACCESS_TOKEN_EXPIRE_SECONDS`、`REFRESH_TOKEN_EXPIRE_SECONDS`、`TOKEN_SLIDING_EXPIRE`、`SESSION_MAX_LIFETIME_SECONDS` | 非秘密，影响安全策略 | 未识别端时的兜底会话配置；按产品与技术共同确认的安全基线配置 |
| `PC_ACCESS_TOKEN_EXPIRE_SECONDS`、`PC_REFRESH_TOKEN_EXPIRE_SECONDS`、`PC_SESSION_MAX_LIFETIME_SECONDS` | 非秘密，影响安全策略 | PC 端 Token 与绝对会话上限策略（2h / 7d / 7d，T-04 固化写入会话快照） |
| `MP_ACCESS_TOKEN_EXPIRE_SECONDS`、`MP_REFRESH_TOKEN_EXPIRE_SECONDS`、`MP_SESSION_MAX_LIFETIME_SECONDS` | 非秘密，影响安全策略 | 移动端/小程序 Token 与绝对会话上限策略（2h / 14d / 30d，T-04 固化写入会话快照） |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS`、`LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | 非秘密，影响防暴力破解 | IP 维度限流（覆盖账密登录、`wx-bind`、`wx-login`、`wx-phone-login`），生产显式核验 |
| `WX_QRCODE_RATE_LIMIT_WINDOW_SECONDS`、`WX_QRCODE_RATE_LIMIT_MAX_ATTEMPTS` | 非秘密，影响防刷限流 | 小程序码生成路由（`/wx-qrcode/generate`）窗口与阈值控制（默认 60s / 10 次） |
| `PUBLIC_REGISTER_ENABLE`、`OAUTH_ENABLE` | 非秘密，影响匿名攻击面 | 一期默认均为 `False` 关闭公网自助注册与第三方 OAuth 跳转，严禁在生产私自开启 |
| `PASSWORD_FAIL_LOCK_THRESHOLD`、`PASSWORD_FAIL_LOCK_SECONDS` | 非秘密，影响防暴力破解 | 账号级连续密码错次锁定策略（5 错锁 15 分钟，登录/高危复核/`wx-bind` 共用） |
| `DATA_ENCRYPTION_KEY`、`DATA_ENCRYPTION_OLD_KEYS` | **秘密** | 独立保管；旧键仅用于受控轮换，不得复制开发密钥到生产 |
| `PROD_CORS_ORIGINS`、`CORS_STRICT_STARTUP`、`ALLOW_METHODS`、`ALLOW_HEADERS`、`ALLOW_CREDENTIALS`、`CORS_EXPOSE_HEADERS` | 非秘密，影响浏览器安全边界 | 生产严格收敛，禁止宽松占位值进入生产 |
| `ALLOWED_HOSTS`、`ALLOW_LOCALHOST_HOSTS`、`LOCALHOST_HOSTS` | 非秘密，影响 Host 校验 | 生产仅允许受控域名和必要回环地址 |
| `WHITE_API_LIST_PATH` | 非秘密，影响匿名访问面 | 两环境分别复核，生产不得沿用调试用白名单 |
| `CAPTCHA_ENABLE`、`CAPTCHA_EXPIRE_SECONDS`、`CAPTCHA_MIN_VERIFY_SECONDS` | 非秘密，影响认证交互与安全 | 按已确认产品规则配置 |
| `PASSWORD_MIN_LENGTH`、`PASSWORD_MAX_LENGTH` | 非秘密 | 使用统一密码策略 |
| `PASSWORD_IMPORT_DEFAULT` | 按敏感默认值管理 | 不得把可用通用密码提交或带入生产；生产导入策略须单独审查 |
| `SCHEDULER_ALLOW_CODE_EXEC` | 非秘密，影响远程代码执行风险 | 生产必须保持关闭 |

### 6.3 MySQL 与连接池

| 变量 | 秘密属性 | 环境策略 |
| :--- | :--- | :--- |
| `DATABASE_TYPE`、`DATABASE_HOST`、`DATABASE_PORT`、`DATABASE_NAME` | 非秘密连接参数 | 使用第 5 章固定约定 |
| `DATABASE_USER` | 账号标识，不是密码 | 生产独立账号并授予最小必要权限 |
| `DATABASE_PASSWORD` | **秘密** | 两环境独立，本地或部署平台注入，不得提交 |
| `DATABASE_ECHO`、`ECHO_POOL` | 非秘密，但可能泄露 SQL 上下文 | 生产关闭非必要调试输出 |
| `POOL_SIZE`、`MAX_OVERFLOW`、`POOL_TIMEOUT`、`POOL_RECYCLE`、`POOL_USE_LIFO`、`POOL_PRE_PING` | 非秘密 | 按容量和数据库限制评审 |
| `AUTOCOMMIT`、`AUTOFLUSH`、`AUTOFETCH`、`EXPIRE_ON_COMMIT` | 非秘密，影响事务行为 | 不未经评审按环境改变语义；默认保持一致 |

### 6.4 Redis

| 变量 | 秘密属性 | 环境策略 |
| :--- | :--- | :--- |
| `REDIS_HOST`、`REDIS_PORT`、`REDIS_DB_NAME` | 非秘密连接参数 | 开发 DB 2；生产 DB 1，最终实例拓扑另行拍板 |
| `REDIS_USER` | 账号标识，不是密码 | 生产独立账号；是否启用 ACL 由生产拓扑评审决定 |
| `REDIS_PASSWORD` | **秘密** | 两环境独立，不得提交或复用 |
| `REDIS_HEALTH_CHECK_INTERVAL`、`REDIS_DEFAULT_CACHE_TTL` | 非秘密 | 按运行时与缓存策略配置 |

### 6.5 OAuth、微信与外部服务

| 变量 | 秘密属性 | 环境策略 |
| :--- | :--- | :--- |
| `OAUTH_DEFAULT_ROLE_IDS` | 非秘密，但影响授权 | 保持安全默认解析口径，不得给第三方自动注册默认授予平台 ADMIN |
| `OAUTH_FRONTEND_FALLBACK`、`OAUTH_ALLOWED_HOSTS` | 非秘密地址与安全边界 | 分环境配置并核验回调地址 |
| `OAUTH_GITHUB_CLIENT_ID`、`OAUTH_GITEE_CLIENT_ID`、`OAUTH_WECHAT_OPEN_APP_ID`、`OAUTH_QQ_APP_ID` | 公开客户端标识 | 分环境管理，不作为秘密，但不得混用环境应用 |
| `OAUTH_GITHUB_CLIENT_SECRET`、`OAUTH_GITEE_CLIENT_SECRET`、`OAUTH_WECHAT_OPEN_APP_SECRET`、`OAUTH_QQ_APP_SECRET` | **秘密** | 两环境独立注入，禁止提交 |
| `OAUTH_STATE_TTL`、`WX_MINI_ACCESS_TOKEN_CACHE_TTL`、`HTTPX_DEFAULT_TIMEOUT` | 非秘密 | 按安全与可用性基线配置 |
| `WX_MINI_APP_ID` | 公开应用标识 | 使用对应环境的小程序应用，不与秘密混同 |
| `WX_MINI_APP_SECRET` | **秘密** | 只允许后端秘密注入；后端 C4 选项 A 防护已合入 `main`，生产前须完成小程序前端 `login_code` 联调门禁 |
| `OPENAI_MODEL`、`OPENAI_BASE_URL` | 非秘密模型与端点配置 | 分环境配置，私有地址按环境管理 |
| `OPENAI_API_KEY` | **秘密** | 两环境独立注入，禁止进入前端或 Git |

### 6.6 运行、上传与其他参数

| 变量 | 秘密属性 | 环境策略 |
| :--- | :--- | :--- |
| `TIMEZONE` | 非秘密 | 全环境统一，避免审计时间语义漂移 |
| `OPERATION_RECORD_METHOD`、`GZIP_MIN_SIZE`、`GZIP_COMPRESS_LEVEL` | 非秘密 | 按性能与审计基线配置 |
| `UPLOAD_FILE_PATH`、`UPLOAD_MACHINE` | 非秘密部署参数 | 按实际存储拓扑配置（ADR-002 已定案对象级留存/目录契约，生产对象存储服务选型与桶配置另行评审） |
| `ALLOWED_EXTENSIONS`、`MAX_FILE_SIZE` | 非秘密，影响安全与资源限制 | 生产显式核验 |
| `EVIDENCE_ALLOWED_EXTENSIONS`、`EVIDENCE_PHOTO_MAX_SIZE`、`EVIDENCE_VIDEO_MAX_SIZE`、`EVIDENCE_CHUNK_THRESHOLD`、`EVIDENCE_CHUNK_SIZE` | 非秘密，现场采证格式/大小与客户端弱网分片边界 | 按 `DEC-005` / `D-04` 统一控制（照片 10MiB、视频 50MiB、>5MiB 提示弱网续传，客户端按 2MiB 分片）；后端私有临时文件聚合后，S3 Multipart 复用存储节点配置且不得小于 5MiB（末片除外），两套分片语义不得混用 |

## 7. 前端与小程序配置边界

前端构建变量会被打包进公开产物，因此只能承载公开配置：

| 配置类别 | 允许内容 | 禁止内容 |
| :--- | :--- | :--- |
| API / WSS 地址 | 对应环境的公开服务地址与路径 | 内网管理地址、带凭证 URL |
| 公共应用标识 | 按平台要求公开的 App ID、构建标识 | App Secret、API Key、Token、私钥 |
| 功能开关与公共样式 | 可公开的构建参数 | 用于绕过权限的所谓“秘密开关” |
| 本地覆盖文件 | 仅保存在 Git 忽略的 `*.local` 或既定本地配置中 | 将真实秘密写入可跟踪 `.env`、`.env.production` 或源码 |

现有 `src/platform-web/.env*` 与 `src/mp-app/.env*` 文件不在本次设计实施范围内，不读取、不修改、不提交。后续整理时必须逐文件判断“公开构建配置可入库”与“真实值只能本地保留”，不能仅凭文件名判断安全性。

微信 `WX_MINI_APP_SECRET` 等秘密只能存在后端秘密来源中，不能进入小程序或 Web 构建变量。

## 8. Compose 与部署清单结构

### 8.1 开发测试 compose

`deploy/dev/docker-compose.yml` 可以继续跟踪，但必须遵守：

1. 服务名、端口、卷名和网络只用于开发测试；
2. MySQL 初始库名为 `wdgc_supervision_test`；
3. `MYSQL_PASSWORD`（`${DATABASE_PASSWORD:?...}`）与 `MYSQL_ROOT_PASSWORD`（`${MYSQL_ROOT_PASSWORD:?...}`）均强制使用环境变量引用、不提供密码默认值；健康检查通过容器内 `MYSQL_PWD` 执行 `SELECT 1`，不硬编码密码；本地 `src/backend/env/.env.dev` 须同时补充 `MYSQL_ROOT_PASSWORD`（后端 `Settings` 按 `extra="ignore"` 忽略，不影响应用加载）；
4. 所有使用说明统一带 `--env-file src/backend/env/.env.dev`；
5. 校验只使用 `config --quiet` 或其他不输出渲染秘密的方式，禁止把完整 `docker compose config` 输出贴入日志或评审。

### 8.2 未来生产部署清单

生产部署清单尚未创建，实施时不得简单复制 `deploy/dev` 后修改几个值。至少重新评审：

- 生产拓扑、网络暴露、TLS、反向代理和防火墙；
- 容器或云服务的选择及资源限制；
- MySQL/Redis 生产实例、最小权限账号和备份恢复；
- 秘密注入、文件权限、日志脱敏和轮换；
- Alembic 迁移、种子、健康检查和回滚；
- Redis 独立实例或共享编号的风险决策。

生产清单只能引用秘密，不得包含可用秘密值。

## 9. 秘密生命周期

### 9.1 创建与保管

- 开发测试秘密保存在本地被忽略配置中。
- 生产秘密由用户或部署平台秘密管理机制创建和保管。
- 文档只记录变量名和注入方式，不记录秘密值。
- 生成、轮换和验证过程不得把秘密打印到聊天、工具输出、日志或 QA 反馈。

### 9.2 轮换

1. 确认轮换范围和需要短暂停止的进程；
2. 在不受公开日志展示的安全通道中生成或提供新秘密；
3. 更新服务端账号和对应环境的秘密来源；
4. 更新 compose 时只改变量引用，不回写秘密值；
5. 重启依赖进程并验证；
6. 检查当前秘密未出现在跟踪文件、diff 和文档中。

轮换 `DATA_ENCRYPTION_KEY` 时，必须先将仍需解密历史数据的旧键保留在 `DATA_ENCRYPTION_OLD_KEYS`，另行制定并验证历史数据重加密与旧键退役计划；不得直接移除仍被历史数据依赖的旧键。

### 9.3 提交前检查

- 确认 `.env.dev` 与未来 `.env.prod` 仍被 Git 忽略；
- 不读取或混入无关 `.env` 文件；
- 使用不会展示秘密上下文的编辑和检查方式；
- 不仅检查文件正文，还检查暂存内容和选择提交的 hunk；
- 发现秘密时先停止提交，不以“开发密码”作为可提交理由。

## 10. 验证设计

### 10.1 开发测试验证

```bash
docker compose --env-file src/backend/env/.env.dev -f deploy/dev/docker-compose.yml config --quiet
```

后端启动后，仅输出允许公开的配置项，例如 `DATABASE_NAME`、`REDIS_DB_NAME`，不得打印 URL、账号密码或完整 Settings。

健康检查至少确认：

- MySQL 连接的是 `wdgc_supervision_test`；
- Redis 使用 DB 2；
- HTTP 健康检查中 MySQL 与 Redis 均正常；
- 任何密码字面量（含开发应用密码与 root 密码）均不出现在治理文件、compose 健康检查和跟踪 diff 中。

### 10.2 生产配置验证（未来执行）

- 在未启动业务写入前，先验证所有必要变量已注入；
- 只输出非秘密配置键和预先批准的名称/编号；
- 确认 `ENVIRONMENT=prod`、`DEBUG=false`、`DATABASE_NAME=wdgc_supervision`；
- 确认生产账号与开发测试账号不共享密码；
- 确认 Redis 拓扑已经拍板且 DB 1 历史测试键未进入生产；
- 按上位规范执行迁移、种子、业务基线、备份恢复和第三方验收。

## 11. 从当前结构到目标结构的实施顺序

本设计完成后，后续实施应按以下顺序单独推进：

1. 在不读取实际秘密的前提下，审计并完善 `.env.example` 的无秘密变量模板；
2. 依据第 6 章核对开发测试配置是否完整，缺失项只修改本地 `.env.dev`，不写回真实秘密；
3. 拍板生产部署平台、秘密注入方式和 Redis 拓扑；
4. 单独设计并评审生产部署清单与生产账号最小权限；
5. 经用户当次授权后创建生产配置实例和生产资源；
6. 按《环境隔离与上线初始化规范》执行空库迁移、种子和业务基线初始化；
7. 完成双环境对照验收后，再允许真实生产流量。

这些步骤均不属于本次“结构设计完成”的已执行事实。

## 12. 当前未决项与非目标

- 生产部署平台与秘密管理产品未选定。
- 生产 Redis 是否使用独立实例未拍板，DB 1 历史测试键未清理。
- 生产 MySQL、Redis、账号、配置和部署清单均未创建。
- `.env.example` 未在本次任务中读取或改写，后续需单独审计其无秘密模板完整性。
- 前端既有环境文件未读取、未修改、未提交。
- 数据盘点脚本 `scripts/data_inventory.py` 与测试库重置脚本 `scripts/reset_test_data.py` 已实现并适配 `2a6fb39`（均仅虚构数据与隔离 SQLite FK 测试验证，未连接真实库执行）；生产上线实施仍属后续任务。
- D1/B1 契约与 B6 生成器已随 ADR-002 合入 `main`（`2a6fb39`），生产对象存储拓扑与 `data_origin` 来源标识仍不在本设计范围。

## 13. 设计验收标准

- [x] 开发测试与生产配置来源及优先级明确。
- [x] Git 跟踪、本地忽略和部署平台秘密边界明确。
- [x] MySQL、Redis 和后端 Settings 配置域已盘点。
- [x] compose 与后端进程的环境变量加载差异明确。
- [x] 前端公开构建值与后端秘密边界明确。
- [x] 独立凭证、轮换、提交前检查和验证方式明确。
- [x] 当前已完成事项与未来生产实施事项明确分离。
- [x] 本设计未创建生产实例、未生成生产秘密、未改变现有运行配置。
