# T-0018 真实 ROS 端到端联调验证报告（2026-12-18）

> **结论**：真实 FastAPI HTTP + SQLite + 真实雨云 ROS 的双层分片链路 **20/20 PASS**。本报告不是阿里云／雨云最终选型定案，也不替代第三方专家独立复核。

## 1. 执行对象与边界

| 项目 | 值 |
| :--- | :--- |
| 工程分支 / 提交 | `feat/t0018-double-layer-upload` / `6ba28ac04b27e6c9bf8e8744565292133d9e9520` |
| Bucket | `wdgc-supervision-evidence-stack-test` |
| S3 Endpoint | `https://cn-nb2.rains3.com` |
| 执行时间 | 2026-12-18 07:42:36～07:44:19 UTC |
| 执行方式 | 项目负责人在本机隐藏输入桶级密钥并运行 `tmp/t0018-ros-e2e/run_ros_e2e.py`；Agent 未持有密钥 |
| 真实组件 | Uvicorn、FastAPI 路由、SQLite、ORM、mp JWT、2MiB 分片、私有聚合、S3 Multipart、ROS VersionId／Legal Hold |
| 测试替身 | 仅 Redis、Scheduler、微信 `code2session`；真实模式没有任何 S3 mock fallback |

测试使用隔离 SQLite、临时企业/项目/成员和默认 S3 节点，不连接生产数据库，不修改现有生产存储节点。测试桶已开启 Versioning/ObjectLock、公共访问关闭、无默认 Retention。

## 2. 真实执行结果

| 验证项 | 真实结果 |
| :--- | :--- |
| 应用启动 | 动态 localhost 端口真实 Uvicorn 启动成功 |
| 测试夹具与凭证 | 创建 SZ 项目任命；桶级密钥加密写入隔离存储节点；其他源非默认 |
| mp 认证 | `mp-password-login` 签发真实 JWT，渠道为 `mp`，租户由 Header 选择 |
| 测试文件 | 流式生成 12MiB 合法 MP4；SHA256=`80e6a2f2225d61c97dd07dac11eee547c5d21d441b5547a5ef77cde533b25d56` |
| 客户端分片 | 6 个 2MiB 分片；按 `[4,1,5,0,3,2]` 乱序 PUT，最终登记 `[0,1,2,3,4,5]` |
| 重复分片 | 第 4 片重复上传幂等，未重复登记 |
| 齐片查询 | GET 返回完整 6 片，状态 `uploading` |
| 最终化 | `complete` 返回 `done`，VersionId 存在，Legal Hold=`on` |
| 完成幂等 | 再次 `complete` 返回同一 VersionId，未重复远端上传 |
| 固化后终止 | 对 DONE 会话调用 abort 被拒绝 |
| 对象元数据 | HeadObject VersionId 与 API 一致，`Metadata.sha256` 一致，ContentLength=12582912 |
| 全文件下载 | GetObject 读取 12582912 字节，完整 SHA256 一致 |
| 对象锁 | GetObjectLegalHold 返回 ON，且绑定相同 VersionId |
| 防删 | 指定 VersionId 删除返回 `AccessDenied`，受保护版本仍存在 |
| S3 分片布局 | HeadObject 返回 3 个 parts，大小分别为 **5MiB／5MiB／2MiB** |
| 测试清理 | Legal Hold OFF 回读成功；删除本次 1 个版本，剩余版本及 DeleteMarker 均为 0 |
| 服务收尾 | Uvicorn 正常关闭，私有工作目录删除成功 |

终端最终输出：`RESULT: PASS`。非敏感结构化结果保存在本机 `tmp/t0018-ros-e2e/last-result.json`，其中 `mode=real`、`status=PASS`、20 个步骤全部 PASS、`work_dir_removed=true`。

## 3. 安全与清理说明

- AccessKey/SecretKey 通过 `getpass` 隐藏输入，未打印、未写入结果文件或仓库。
- 清理仅针对本次 API 返回的确定性 `remote_key`；先解除 Legal Hold，再列举并删除该键全部版本和 DeleteMarker。
- 未设置真实 3 年／5 年／永久 Retention，未执行销毁审批或生产数据操作。
- 本次证明的是“后端 API 到真实 ROS”的端到端链路；微信物理设备的文件读取和网络行为不在本次覆盖内。

## 4. 当前裁定与后续门禁

**真实 ROS 双层分片技术联调通过，可提交第三方专家独立复核。**

T-0018 仍保持进行中，最终选型前还需：实例级高权绕过矩阵、实际成本、阿里云同矩阵对照；真实 MySQL 与微信真机分别作为部署和移动端验收边界，不以本次 SQLite／测试 `code2session` 结果替代。
