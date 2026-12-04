# 一期底座安全加固（阶段一）与 DEC-005 结构就绪及 B6 重建（阶段二）验证报告

- **验证日期**：2026-12-03
- **工程分支**：`feat/hardening-and-dec005-prep`（基于 `main` 基线 `bf4fec0`；待第三方专家复核后合并 `main`）
- **协同基线**：`wdgc-supervision-evidence-collab` `main` `51daf2f`（[`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](../01-review-reports/E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)）
- **B6 契约版本 / SSOT 指纹**：`2026-12-03-dec005-v2` / `69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`

---

## 1. 分阶段交付提交索引（`feat/hardening-and-dec005-prep`）

| 提交 SHA | 阶段与范围 | 核心交付摘要 |
| :---: | :--- | :--- |
| `fd36f31` | 阶段一后端 (`S-01~S-05`, `B-01~B-05`, `§1.4 P1`) | `UserUpdateSchema` 去密＋超管保护＋按 `user_id` 防暴破锁；旧重置/注册/OAuth 路由停用＋小程序码鉴权限流；`OperationLogRoute` 裸串 JWT 脱敏＋SQLite 事务提交后落库修复 30s 锁死；`ACCESS_TOKEN` Redis 一致性校验＋WS `pwd_must_change` 拦截＋原子 `INCR/EXPIRE` 计数＋端型route绑定＋防 IDOR/兼容过期 Token 登出；`list_members`/`list_projects`/`list_project_members` 权限收敛；冻结清会话仅限 `status=0` 且移至 `commit()` 后；低权不可撤高权(`EX-02`)；禁 `SYSADMIN` 绑入租户＋软删释放账号/手机号＋`SAVEPOINT` 异常隔离 |
| `1f4a689` | 阶段一双端 (`F-01~F-02`) | `platform-web` 补齐 `disableMember`/`transferOwner`/`bindMember` 必填参数、`userAdmin` 受控重置密码/启停/解绑接口、`login` 清理硬编码密码与已停用入口；`mp-app` `alova.ts` 放行 `2xx`＋透传 `error_code`＋修正 `Content-Type`、`wx-phone-login` 补 `login_code`＋新增 `wx-bind`、`mine` 改密后清本地缓存重登 |
| `3fed149` | 阶段二结构 (`D-01~D-02`) | 单头 Alembic 迁移 `e1f2a3b4c5d6`；`emp_no` 自动生成 `EMP-{HEX8}`＋禁改＋离职不复用；`AdminAccountSchema` 支持仅填手机号；`project_code` 自动生成 `PRJ-YYYY-{HEX8}`＋`project_record_no`＋实开/实竣日期＋项目四态不可逆 `COMPLETED`＋`STOPPED`/`COMPLETED` 写拦截；平台 `wx-unbind`(仅清 `mp` 会话)＋全站停用防僵尸 Owner 守卫；节点库 `min_duty_role` (`SA`/`SP`/`SZ`)＋`biz_project_node`/`biz_project_node_review` 按部位多建、角色/危大双重门禁、极简四态与总监批注 |
| `6f16b6e` | 阶段二契约 (`D-03`) | `evidence_contract/` 8 项按 `DEC-005` 重构（删 `MONITOR_RAW`、全国通用 `B001`、`DOC_NO_PATTERN` 支持 `.` 与 `.JPG` 纸质翻拍、`B010` 放宽至 256 字兼容 215/215 原文、解锁 `P` 类隐患/险情视频、17 位毫秒＋序号防撞名、`B304` 全段校验、归一 UTC 毫秒、00 防误降档＋`build_*_relpath("00")` 显式报错）＋同步更新 `node_library/service.py`＋重生成 `docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| `5907f9a` | 阶段二预研与文档 (`D-04~D-05`) | `deploy/dev/nginx.conf` 放宽 `/api/` 上传体至 100m 与 180s 超时；`mp-app/manifest.config.ts` 与 `src/utils/evidenceCapture.ts` 锁定强制相机 `sourceType: ['camera']` 与 3~60s 录像参数；刷新根目录 `README.md`、`docs/README.md` 与 `system-architecture-design.md` 历史警示横幅 |

---

## 2. 自动化实测结果（最后改动后全量复跑实录）

| 检查项 | 执行命令与工作目录 | 实测结果 | 跳过/范围说明 |
| :--- | :--- | :--- | :--- |
| 后端全量测试 | `cd src/backend && .venv/bin/pytest -q -rs < /dev/null` | **`857 passed, 14 skipped` (0 failed, 366.30s)** | 14 skipped 均因默认隔离 SQLite 无 `SELECT FOR UPDATE` 或未设置 `TEST_MYSQL_URL`（涉及 `test_identity_closure_mysql.py` 3、`test_node_library_mysql.py` 2、`test_tenant_mysql_round2.py` 7、`test_tenant_identity_closure.py` 2）；真机 MySQL 并发互斥尚未本次复跑 |
| Alembic 单头检查 | `cd src/backend && .venv/bin/alembic heads` | **`e1f2a3b4c5d6 (head)`** | 单头，且 `test_migrations.py` 验证自举库与元数据零漂移 |
| B6 契约零漂移检查 | `src/backend/.venv/bin/python scripts/generate_prd_ch6_contract.py --check` | **退出码 0（与 SSOT 零漂移）** | 指纹：`69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`；含 `215/215` `risk_desc` 实测校验 |
| 改动后端模块 Ruff | `cd src/backend && .venv/bin/ruff check ...` | **`All checks passed!` (0 errors)** | 全仓含上游遗留共 171 项质量债务（较基线 177 项下降，未顺带改动上游无涉文件） |
| 平台端 (`platform-web`) | `cd src/platform-web && npx vitest run && npx vue-tsc --noEmit && npm run build` | **`6 passed (51 tests)` + 类型/Vite 构建退出 0** | 最后编辑后复跑通过 |
| 移动端 (`mp-app`) | `cd src/mp-app && npx vue-tsc --noEmit && npm run build:mp-weixin && npm run build:h5` | **类型/`mp-weixin`/`H5` 构建均退出 0** | 产物编译验证通过；微信开发者工具真机预览尚未执行 |

---

## 3. `D-04` 小程序实拍前置预研结论与边界（诚实口径）

1. **微信官方与前端封装参数（[`src/mp-app/src/utils/evidenceCapture.ts`](../../src/mp-app/src/utils/evidenceCapture.ts)）**：
   - 采集来源强制锁死 `sourceType: ['camera']`（严禁出现 `'album'`）；
   - `wx.chooseMedia` / `uni.chooseMedia` 微信原生单段录像硬上限为 **`60s`**，工具类钳制为 **`3s ~ 60s`**（建议业务推荐 **15~30s** 控制体积与弱网耗时）；
   - 前端阈值：`MAX_PHOTO_UPLOAD_BYTES = 10 MB`、`MAX_VIDEO_UPLOAD_BYTES = 50 MB`、`CHUNK_UPLOAD_THRESHOLD_BYTES = 5 MB`、`CHUNK_SIZE_BYTES = 2 MB`（启用 `uni.compressVideo` 降级保护）。
2. **本地后端与代理上限核查及合成负载实测（1 / 10 / 20 / 50 MB）**：
   - `deploy/dev/nginx.conf` `/api/` 已放宽至 `client_max_body_size 100m`、`proxy_send_timeout 180s`、`proxy_read_timeout 180s`、`proxy_request_buffering off`；
   - **已检出后续 B2/B3 必改阻塞点**：当前原生上传配置 [`src/backend/app/config/setting.py`](../../src/backend/app/config/setting.py#L244-L254) `MAX_FILE_SIZE = 10485760`（10.0 MB）、`ALLOWED_EXTENSIONS` 不含 `.mp4`（`MP4_ALLOWED = False`），且 [`upload_util.py`](../../src/backend/app/utils/upload_util.py#L63-L78) `MIME_TYPE_MAPPING` 尚无 `video/mp4`；B2/B3 新增专用证据直传/分片上传接口时须放开 `.MP4`/大文件分片（建议按 2 MB 分片）；
   - 本机 ASGI 流式接收＋`SHA256` 实测（内存合成负载，非真机网络）：`1 MB` = 12.7 ms（服务端哈希 5.85 ms）、`10 MB` = 103.4 ms（55.42 ms）、`20 MB` = 212.2 ms（123.06 ms）、`50 MB` = 486.9 ms（279.82 ms）。
3. **未验证范围声明**：**尚未执行微信小程序真实物理真机实测**（真机摄像头不同机型的实际编码码率/30s与60s成片体积、真机 `compressVideo` 压缩率、`scope.camera`/`scope.record` 真机授权交互与弱网断网续传真实表现仍待 B2/B3 真机 PoC 补测）。
