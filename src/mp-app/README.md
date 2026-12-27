# 危大工程监理履职 · 微信小程序（`src/mp-app`）

基于 **uni-app（Vue 3 + TypeScript + Vite）+ `@wot-ui/ui` + 标准 Flex/SCSS**（已彻底移除 UnoCSS、ECharts 及旧示范页 / PoC 页）。

## 页面清单（全轨 9 页，直连真实后端 API）

- `P-MP-01` `pages/login/index`：登录与项目切换（`mp-password-login` / `wx-login` / `wx-bind` / `wx-phone-login`）
- `P-MP-02` `pages/home/index`：身份首页与工作台统计
- `P-MP-03` `pages/tasks/index`：项目节点任务（选加 / 作废空白 / 详情）
- `P-MP-04` `pages/capture/index`：现场相机实拍（常规履证，严格禁相册；勾选发现风险仅转 `pending_rectify`，绝不将常规照转为 `_QZ`）
- `P-MP-05` `pages/hazard/index`：隐患整改复查与销项（5 环节独立随拍固化、4 项 `sealed` 齐件核验、独立 `submit_note`/`rectify_note`、冻结/停工/竣工读写分离）
- `P-MP-06` `pages/special-evidence/index`：专项取证（`00_非清单影像`，显式 `stage_code`）
- `P-MP-07` `pages/director-review/index`：总监审阅批注（停工/竣工仍可追加批注、即时哈希核验、篡改阻断预览）
- `P-MP-08` `pages/upload-queue/index`：弱网上传队列（`2MiB/片` 分片断点续传）
- `P-USER-01` `pages/profile/index`：个人中心（脱敏手机号、项目任命、修改密码、退出登录）

## 开发与校验

环境要求：Node `>= 22.12.0`、`pnpm 9.x`（仓库不保存真实微信 AppID，联调前在本地填写）。

```bash
pnpm install --frozen-lockfile
pnpm type-check
pnpm test
pnpm lint
pnpm build:h5
pnpm build:mp-weixin
```

## 生产构建说明

`src/mp-app/.env.production` 与 `.env.development` 均为本机配置，切勿提交密钥或真实域名；部署前须在本地忽略的 `.env.production.local` 中配置实际后端地址。
