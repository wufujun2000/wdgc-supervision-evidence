# T-0024 五项专家返修验证报告（2026-12-18）

> **目的**：响应 `E-review-t0018-double-layer-upload-2026-12-18.md`（`c108e98`）的 `Request Changes`，记录 B-01～B-03、P1-01、P1-03 的修复、slow 独立内审及最终实跑证据。本报告不替代第三方专家复验。

## 1. 返修范围与分工

- 基线：`feat/t0018-double-layer-upload @ 37ad3f3b86f195a6bc7e55f104eaec0ed7caa998`。
- 主代理：修复契约、集成与最终验证。
- smol：后端与移动端编码、针对性测试及 slow 发现问题收口。
- slow：两轮独立技术内审，报告见 `internal-reviews/TR-20261218-t0024-expert-remediation{,-2}.md`。

## 2. 五项专家问题关闭情况

| 编号 | 修复结果 | 关键回归证据 |
| :--- | :--- | :--- |
| **B-01** | `OperationLogRoute` 对 octet-stream／已消费流不再读取 body/form；未消费无缓存的非 form 请求仅做 64KiB+1 有界 stream 读取，Content-Length 超限直接跳过，绝不回退无界 `request.body()` | 正常及重复 PUT 无“操作日志采集异常”；body/form 读取为 0；日志只有安全元数据，普通缓存 JSON/form 日志保持；改 Content-Type 的大包重复 PUT 同样不能绕过 |
| **B-02** | `complete` 超时改为 15 分钟；移动端只发送一次 complete，409／网络／超时／5xx 先 GET，再进入 done、remote_uploading 或 failed；后端上游失败返回 HTTP 502 并持久化 failed | `complete → 409/timeout → GET remote_uploading → poll done` 均只调用一次 complete；非 409 4xx 直接失败；真实 HTTP `502 → GET failed → complete done` 通过 |
| **B-03** | 两处 `Promise.withResolvers` 改为 ES6 `new Promise` | `src/mp-app/src` 检索命中 0；Vitest、vue-tsc、ESLint、微信构建通过 |
| **P1-01** | create／put／complete 仅允许 `IN_SUPERVISION`；非在监返回 409 + `PROJECT_WRITE_FORBIDDEN_IN_STATUS` | 筹备、停工、竣工三种状态均被阻断；同项目成员仍可 GET／abort 旧会话，跨租户与非成员仍拒绝 |
| **P1-03** | JPEG 文件头校验不变，EOI 改为尾部最多 65536 字节窗口检测；PDF／MP4 未放宽 | 厂商追加字节通过，EOI 超出窗口或缺失仍拒绝；窗口边界 65534／65535 字节测试通过 |

## 3. slow 内审结论

1. 第一轮：`Ready with Minor Comments`，五项均关闭；追加发现改 Content-Type 绕过日志防护（P2）及 GET/abort 被项目写状态误伤（P3）。
2. smol 已完成上述两项收口；第二轮：`Ready with Minor Comments`，**P0／P1／P2 均为 0**，五项原问题无回潮。
3. 第二轮仅留两项非阻断 P3：逐条 ASGI stream 超限关闭分支的自动化测试可继续加强；未消费表单的既有无界 `request.form()` 行为不属于本次分片链路，未顺带扩大修改。

## 4. 最终实跑结果

| 验证 | 结果 |
| :--- | :--- |
| 后端四组目标测试 | **39 passed in 17.69s** |
| 操作日志相关既有安全回归 | **2 passed, 32 deselected** |
| 后端 Ruff（变更文件） | PASS |
| 移动端 Vitest | **23 passed（2 files）** |
| `vue-tsc --noEmit` 与变更文件 ESLint | PASS |
| `Promise.withResolvers` 检索 | **0 命中** |
| `uni build -p mp-weixin` | PASS；仅有既有 Sass／UnoCSS 警告 |
| 真实 Uvicorn + SQLite + API（S3 mock） | **20/20 PASS**；操作日志流告警与 `Stream consumed` 均为 0，工作目录已清理 |
| `python3 scripts/tech_self_check.py --base origin/main` | **PASS，exit 0**；Alembic 单头 `e7f8a9b0c1d2`、B6 零漂移、13 个变更 Python 文件 Ruff、`vendor/` 零改动 |
| 洁净度 | `git diff --check` 通过；本地未跟踪 `.env*` 未读取、未提交 |

## 5. 未覆盖边界

- 本轮未重新执行真实 ROS 云端写入；送审基线的真实 ROS 20/20 证据仍由 `t0018-real-ros-e2e-verification-2026-12-18.md` 独立记录。本轮 HTTP 回归使用 Fake S3。
- 未执行真实 MySQL 8.0 行锁／多连接并发、反向代理长请求、微信开发者工具或物理真机验证。
- T-0018 继续保留雨云 ROS 实例级高权确认、成本测算与 ADR-004；本报告不构成 T-0018 最终关单依据。
