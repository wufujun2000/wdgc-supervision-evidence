# T-0010 微信小程序真机联调预检报告（2026-12-20）

> **状态**：联调代码与本地预检已完成；真实微信开发者工具、Android/iOS 物理真机、真实 `code2session` 与 ROS 真机上传尚未执行。本报告不构成真机验收或生产上线放行。

## 1. 联调入口与行为边界

- 基线：`main@8d29bf2`，已包含 T-0024 双层分片返修及专家放行合入链。
- 微信小程序账密登录已接入既有 `POST /system/auth/mp-password-login`：每次通过 `uni.login` 获取新 code，后端先执行 `code2session`，再校验账密并签发 `channel=mp` 会话；该路径不建立 `openid` 绑定。非微信端仍使用通用账密登录。
- 微信快捷登录保持既有闭环：`wx-login → WX_OPENID_UNBOUND → wx-bind → 新 code → wx-login`。
- 真实手机号一键登录、正式隐私保护指引及定位接口上线审核仍由 **T-0015 DoD 第 35 条**承接，不计入本卡测试号结案范围。
- 工作台「开发者工具 → 真机证据 PoC」提供以下操作：
  - 输入在监项目 ID，强制相机拍摄纸质单据；
  - 30s / 60s 两档录像，展示原片体积、压缩后体积、时长及压缩比；
  - 验证相机、麦克风与 GPS 授权；GPS 摘要仅保留授权状态与精度，不复制经纬度；
  - 复用既有 `evidenceUpload` 执行器上传、取消及恢复，展示服务端确认分片进度、对象键、`VersionId` 与 Legal Hold 状态；
  - 复制白名单实测摘要，不导出原始异常、本地路径、经纬度、会话 ID、密码或密钥。
- 新增页面使用语义化 Flex/SCSS；上传逻辑未另建状态机，客户端不直连 S3。

## 2. 本次实际运行的预检

| 检查 | 实际结果 |
| :--- | :--- |
| `cd src/mp-app && npx vitest run` | **29 passed（5 files）**；含专用/通用登录分流、新 code 与不调用 `wxBind`、摘要脱敏、30s/60s 录像元数据、既有分片恢复 |
| `cd src/mp-app && npx vue-tsc --noEmit` | PASS |
| `cd src/mp-app && npx eslint <本次变更文件>` | PASS |
| `cd src/backend && .venv/bin/pytest -q tests/test_wx_mini_service.py tests/test_evidence_upload.py` | **33 passed** |
| `cd src/backend && .venv/bin/pytest -q tests/test_t0019_b2_backend_precursor.py -k t01_mp_password_login_channel_and_redaction` | **1 passed**；既有 Pydantic 弃用警告 1 条 |
| `cd src/mp-app && npm run build:mp-weixin` | PASS；产物 `src/mp-app/dist/build/mp-weixin`；仅既有 Sass/UnoCSS 警告 |
| `cd src/mp-app && npm run build:h5` | PASS；共享登录页条件编译通过；仅既有 Sass/UnoCSS 警告 |
| `python3 scripts/tech_self_check.py --base main` | PASS，退出码 0；详见 `internal-reviews/TR-20261220-t0010-mp-poc.md` |

微信构建包已核对包含 `evidence-poc` 路由、`/mp-password-login` 与白名单摘要实现。现有本地 `.env*` 未读取、未修改、未纳入交付。

## 3. 真机执行条件

1. 一台可运行微信开发者工具的 Windows/Mac 执行机，以及安卓、iOS 物理真机各一台。
2. 测试号 AppID/AppSecret 只在联调执行机本机安全配置；严禁写入 Git、飞书看板、报告或剪贴板摘要。
3. 后端可通过局域网或 Tailscale 被两台真机访问；本机安全准备 Redis、测试数据库、ROS 测试配置、普通权限测试账号及一个 `IN_SUPERVISION` 项目。
4. 测试账号与项目仅用于联调；不得对生产对象设置长期不可删除锁。

## 4. 真机验收操作口径

### 4.1 登录

- 小程序专用账密登录：分别验证正确/错误账密；确认真实 `code2session` 调用、`channel=mp` 会话及错误时无自动绑定。
- 微信绑定与快捷登录：未绑定 OpenID 先返回 `WX_OPENID_UNBOUND`，账密复核绑定后用新 code 快捷登录成功；重复绑定同一 OpenID 保持幂等。
- 不把手机号一键登录列为测试号已测项。

### 4.2 实拍与授权

- 两台设备分别记录型号、系统与微信基础库版本。
- 强制相机拍照，确认无相册入口；检查纸质单据文字、边角与防抖清晰度。
- 分别录制 30s、60s 视频，记录原片体积、`compressVideo` 后体积与压缩比，并检查播放可用性。
- 验证相机、麦克风、GPS 授权允许与拒绝路径；摘要不得出现经纬度。

### 4.3 双层分片与恢复

- 所有文件统一走 `/mp/evidence/multipart`；客户端固定 2MiB 分片，后端聚合后以至少 5MiB S3 Multipart 固化到 ROS。
- 至少上传一个已确认分片后断网，恢复网络；确认客户端先查询会话并以服务端 `received_chunks` 为准补片，不依赖本地进度臆断。
- 上传中取消，确认会话保留；使用同一文件恢复，最终取得对象键、`VersionId` 与 Legal Hold 状态。
- 对真机 JPEG 验证尾 64KiB 窗口兼容性；T-0024 的合成边界测试不能替代真实机型照片。
- 每项从页面复制白名单摘要并附设备、网络、进度和远端结果；原始异常仅保留在联调页面，不粘贴到报告。

## 5. 当前结论与未覆盖范围

现有 3～60s 时长、10MiB 照片、50MiB 视频、2MiB 客户端分片等数值属于工程约束，**不是多机型实测后的最优参数建议**。待安卓/iOS 真实数据形成后，另出最终实测报告并给出参数建议。

当前未执行：微信开发者工具、Android/iOS 物理真机、真实微信 `code2session`、真实 ROS 上传、真机弱网 409 恢复、真机 JPEG 尾字节与剪贴板行为。上述项目不得由本预检的单元测试或构建结果替代。
