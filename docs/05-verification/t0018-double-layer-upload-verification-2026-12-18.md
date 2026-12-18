# T-0018 双层分片上传工程验证报告（2026-12-18）

> **范围**：客户端严格 2MiB 分片断点续传 → 后端私有临时文件聚合与校验 → 服务端 5MiB S3 Multipart → VersionId + Legal Hold ON。本文只证明本地代码、假 S3、SQLite 与构建验证，不把真实微信设备或真实 ROS 联调写成已通过。

## 1. 交付边界

- 后端新增 `/api/v1/mp/evidence/multipart` 专用链路，全部路由使用 `require_mp_channel`，并校验租户、项目任命、会话所有权和只读上下文。
- 客户端新增可复用 API 与上传执行器，并接入 `uploadCapturedEvidence`；未虚构不存在的 B3 项目选择或证据提交页面。
- 通用 `S3StorageAdapter._sync_upload` 返回契约未改变；新增证据专用保护上传方法。
- 节点提交、项目竣工 Retention 转交、销毁审批属于独立业务链路，不在本次改动中冒充完成。

## 2. API 与持久化

| 接口 | 行为 |
| :--- | :--- |
| `POST /init` | 校验项目成员、文件类型/大小/ContentType，选择并绑定默认 S3 节点，创建 2MiB 分片会话与私有临时文件 |
| `GET /{session_id}` | 返回公开会话状态和已持久化的 0-based 分片序号，不泄露临时路径、节点 ID 或凭证 |
| `PUT /{session_id}/chunks/{chunk_index}` | 原始字节 + `X-Chunk-SHA256`；支持乱序、幂等重试、冲突拒绝、偏移写入与 fsync |
| `POST /{session_id}/complete` | 缺片拒绝，完整 SHA256 与文件签名校验，条件状态机防并发重复，失败可重试 |
| `DELETE /{session_id}` | 终止未完成会话并清理临时文件；不得删除已固化对象 |

新增 `biz_evidence_upload_session` 与 `biz_evidence_upload_chunk`。分片表以 `(session_id, chunk_index)` 唯一约束保证同序号幂等；会话持久化存储节点、文件摘要、状态、过期时间、远端键、VersionId、Legal Hold 和乐观锁版本。

## 3. 双层分片行为

- 客户端非末片严格 2MiB，末片按文件大小计算；先流式计算完整 SHA256，再逐片计算分片 SHA256。
- 断点恢复以服务端 `received_chunks` 为准，只补缺失片；本地记录只用于找回会话，不能替代服务端事实。
- 后端临时文件位于私有 `BASE_DIR/tmp/evidence_uploads`，按偏移写入，完整文件校验通过后才允许远端上传。
- 证据远端配置固定为 `multipart_part_size=5`、`multipart_concurrency=2`、`multipart_memory_budget=32`；通用 S3 下限未降低。
- 远端上传前验证 Bucket Versioning 与 ObjectLock；同键同 SHA 可恢复“远端成功、数据库失败”，同键异 SHA 拒绝覆盖；按返回 VersionId 设置 Legal Hold ON。
- 移动端 `failed` 会话可继续补片或重试完成；网络/5xx 有界退避，409 先刷新服务端状态，取消保留会话，完成后清理本地会话。
- 真实 Uvicorn 联调曾暴露 init 成功后首片 PUT 偶发“会话不存在”：请求级事务尚未对下一请求可见。init、chunk、abort 现由控制器在返回响应前显式提交，关闭真实 HTTP 下的读旧事务竞态；服务层仍可由调用方管理事务。
- 过期会话统一转为 `expired`，客户端自动重建；POSIX 聚合目录/文件分别为 `0700`/`0600`。远端最终化使用 15 分钟租约和唯一 token，DONE 提交失败或陈旧 `remote_uploading` 可按同键 SHA 恢复，旧 token 不得覆盖新结果；移动端轮询超时后触发一次恢复，409 仅刷新并停止。
- 原 `d6e7f8a9b0c1` 保持不变，独立 `e7f8a9b0c1d2` 为已执行过原迁移的数据库补齐租约字段。聚合临时目录的持久卷与多副本约束已写入架构文档。

## 4. 本次实跑结果

| 验证 | 命令/范围 | 结果 |
| :--- | :--- | :---: |
| 后端行为与回归 | `pytest tests/test_evidence_upload.py tests/test_s3_evidence_upload.py tests/test_s3_adapter_paths.py tests/test_migrations.py` | **27 passed** |
| 后端静态检查 | 对新增/修改后端文件执行 `ruff check --no-fix` | PASS |
| Alembic 单头 | `.venv/bin/alembic heads` | `e7f8a9b0c1d2 (head)` |
| 新迁移往返 | 已执行 `d6e7f8a9b0c1` 的独立 SQLite → `upgrade head` → `downgrade d6e7f8a9b0c1` → `upgrade head` | PASS；验证旧库补列路径，不是仅 `create_all` |
| 移动端单元测试 | `vitest run`，2 个测试文件 | **19 passed** |
| 移动端类型检查 | `vue-tsc --noEmit` | PASS |
| 移动端 lint | 对新增/修改 TS 文件执行 ESLint | PASS |
| 微信小程序构建 | `uni build -p mp-weixin` | PASS；仅有现存 Sass/UnoCSS 警告 |
| 真实 HTTP 联调脚本 | `ROS_E2E_MOCK=1 .../run_ros_e2e.py`：真实 Uvicorn/SQLite/API，仅 Redis、Scheduler、code2session 与 S3 为替身 | 竞态修复后连续 **3 次 20/20 PASS**；最终加固复跑 **20/20 PASS**；6 个客户端分片、3 个 5/5/2MiB S3 parts、Legal Hold 与清理均通过 |

### 迁移验证边界

直接从空库执行全部历史迁移时，既有 `2026_10_22_2240_e082c18b2f01.py` 在 `example_demo` 上抛出 `NoSuchTableError`。该问题早于本变更且不在本次范围内；新迁移采用上述父版本基线进行隔离往返验证，未修改旧迁移。

## 5. 内部自审闭环

- 首轮：`internal-reviews/TR-20261218-t0018-double-layer-upload.md`，`Needs Rework`。
- 第二轮：`internal-reviews/TR-20261218-t0018-double-layer-upload-2.md`，发现移动端未触发租约恢复，继续返修。
- 第三轮：`internal-reviews/TR-20261218-t0018-double-layer-upload-3.md`，裁定 **`Ready with Minor Comments`**，无 P0/P1。
- 随后已更新文档计数、提交独立迁移及其真实 upgrade/downgrade 证据、补齐 put/complete 临时文件缺失直接测试，并将范围 `FOR UPDATE` 清理改为逐行条件更新。剩余非阻断项：客户端不再回访的 `remote_uploading` 会话尚无自动临时文件回收任务，需在后续运维清理机制中处理。

## 6. 未覆盖项

1. 微信真机 `FileSystemManager.readFile(position/length)`、raw ArrayBuffer 请求和真实后端联调。
2. 真实 MySQL 迁移与并发行为。
3. 真实“后端 API 分片 → 私有聚合 → 5MiB Multipart → VersionId + Legal Hold”已于后续提交 `6ba28ac04b` 对应工作区完成 **20/20 PASS**，见 [`t0018-real-ros-e2e-verification-2026-12-18.md`](./t0018-real-ros-e2e-verification-2026-12-18.md)；微信物理设备到后端的真实链路仍待真机验收。
4. 真实 3 年／5 年留存、实例级高权绕过、实际账单和阿里云对照。

因此，**2MiB 兼容问题已完成工程实现、本地验证及真实 ROS 后端链路联调；T-0018 最终选型与微信真机验收仍未完成。**
