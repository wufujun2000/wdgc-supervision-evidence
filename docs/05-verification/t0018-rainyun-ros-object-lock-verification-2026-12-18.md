# T-0018 雨云 ROS 对象锁与分片上传实测报告（2026-12-18）

> **报告边界**：这是雨云 ROS 的单项技术 PoC 报告，不是阿里云／雨云最终选型定案。阿里云对照实测、实际账单与高权账号完整矩阵尚未完成，T-0018 不得据此直接关单。
>
> **基准**：工程仓 `90a8518`｜协同仓 `dbc50de`｜需求锚点：协同仓 PRD r17（看板登记 `8b35f58`）及《业务基线与硬约束汇总》§1、§3、§5。

## 1. 通俗结论

雨云这个测试桶已经证明可以锁住证据：未竣工时挂 Legal Hold，竣工后把保护责任交给指定截止时间的 Retention。解除 Legal Hold 后，保留期内的原文件版本仍不能删除；本次设置的 180 秒保留期到期后，可以按权限受控删除。

普通上传、下载和 5MiB 分片上传均通过。**2MiB 直接作为 S3 分片未通过**，不能按当前 PRD 文字直接照搬实现；后续应采用 5MiB 分片、应用层分片映射，或按基线变更流程调整口径。

**单项裁定：ROS 核心对象锁技术 PoC 通过（带下述边界）；最终供应商选型待定。**

## 2. 测试对象与证据方式

| 项目 | 值 |
| :--- | :--- |
| 实例 | 浙江宁波 `#15313` |
| Bucket | `wdgc-supervision-evidence-stack-test` |
| S3 Endpoint | `https://cn-nb2.rains3.com` |
| 公共访问 | 项目负责人已在控制台关闭 |
| 认证 | 桶级 AccessKey/SecretKey；未写入聊天、脚本或仓库 |
| 云端执行方式 | 项目负责人在本机隐藏输入密钥并运行脚本，回传完整终端输出；Agent 未持有密钥、未直接调用云端写接口 |
| 脚本本地验证 | Agent 已对脚本执行语法检查及 Fake Client 行为测试；该本地验证不等同于云端能力证明 |

报告中的云端结果均来自上述真实终端回传，不把脚本本地模拟结果计入云厂商能力证据。

## 3. 实测结果矩阵

| 能力 | 实测动作与结果 | 判定 |
| :--- | :--- | :---: |
| 基础连接 | `ListObjectsV2` 成功，测试开始时返回 0 条 | PASS |
| 基础上传下载 | 小文件 `PutObject`／`GetObject` 成功，内容与 SHA256 一致 | PASS |
| 基础清理 | 测试对象 `DeleteObject` 成功 | PASS |
| 2MiB 直接分片 | 50MiB 文件按 2MiB 上传 25 片成功，`CompleteMultipartUpload` 返回 `EntityTooSmall (HTTP 400)`；随后 `AbortMultipartUpload` 清理成功 | **FAIL** |
| 5MiB 分片 | 50MiB 文件按 5MiB 上传 10 片，合并、下载大小及 SHA256 均正确；对象删除成功 | PASS |
| 版本控制 | `PutBucketVersioning(Enabled)` 成功，回读 `Enabled` | PASS |
| Object Lock 配置 | `PutObjectLockConfiguration(Enabled)` 成功，回读 `Enabled`；`DefaultRetention` 未设置 | PASS |
| Legal Hold | ON/OFF 设置及回读均成功 | PASS |
| 指定版本删除保护 | Legal Hold ON 时，带 `VersionId` 删除返回 `AccessDenied (HTTP 403)` | PASS |
| 同名覆盖语义 | 覆盖产生新版本；按原 `VersionId` 读取，受保护原版本内容保持不变 | PASS |
| 普通删除语义 | 普通 `DeleteObject` 产生 DeleteMarker；按原 `VersionId` 读取，原版本仍可完整读取 | PASS |
| Legal Hold → Retention 转交 | 设置 180 秒 `COMPLIANCE` Retention 后解除 Legal Hold；保留期内指定版本删除仍返回 `AccessDenied (HTTP 403)` | PASS |
| 到期受控销毁 | 等待 183 秒后，指定对象版本删除成功 | PASS |
| 测试清理 | 各测试脚本均报告对应测试对象、版本及删除标记清理成功 | PASS |

## 4. 对业务基线的映射

| 基线要求 | 本次证明 | 边界 |
| :--- | :--- | :--- |
| 未竣工无限期防删改 | Legal Hold ON 可阻止指定版本删除；同名覆盖和普通删除不破坏原版本 | 未进行跨天、跨年的持续锁定观察 |
| 竣工后转 3 年／5 年保留 | `RetainUntilDate` + `COMPLIANCE` 机制通过 180 秒短锁验证 | **未实际设置或等待 3 年／5 年**；正式接入前仍需确认允许的最长期限和日期精度 |
| 永久档 | 可让 Legal Hold 常驻 ON，不依赖 Retention 到期时间 | 已验证 ON/OFF 控制；未做永久在线观察，授权账号可按受控流程解除 |
| 锁责任转交 | Legal Hold OFF 后，Retention 独立阻断删除 | 180 秒短锁链路已通过 |
| 到期受控销毁 | 到期后指定版本可删除 | 仍需由后端实现固定销毁角色、双人复核及审计，不能依赖人工控制台删除 |
| 2MiB／片 | 雨云拒绝 2MiB 直接 S3 分片，5MiB 可用 | 需应用层映射或基线处置，不得静默把 PRD 改成 5MiB |

### 版本化语义说明

“普通删除返回成功”不等于受保护证据被删除。在版本化 Bucket 中，普通删除会生成 DeleteMarker，同名覆盖会生成新版本；本次已验证原 `VersionId` 的内容仍保持不变。业务侧应把“原证据不可变”和“当前展示版本可更新”分开处理，并永久保存证据原版本 ID。

## 5. 权限与覆盖边界

- 本次使用的桶级密钥能够修改版本控制、Object Lock、Legal Hold 和 Retention，具备较高桶管理权限；该凭证在 COMPLIANCE Retention 生效期间仍无法删除受保护版本。
- **尚未使用独立实例级密钥或主账号执行绕过测试**，因此不得把本次结果扩大为“所有高权账号均已验证”。
- 未测试 `GOVERNANCE` 模式；业务定案优先使用本次已验证的 `COMPLIANCE` 模式。
- 未验证 3 年／5 年实际上限、跨区域双备份、长期 SLA、监管认证或司法有效性；这些不能由短期 API PoC 替代。

## 6. 测试后资源状态

- Bucket 保持 `Versioning=Enabled`、`ObjectLock=Enabled`；这是负责人明确授权的测试配置变更。
- 未设置 `DefaultRetention`，未写入真实 3 年、5 年或永久保留期限。
- 公共访问保持关闭。
- 各脚本均报告测试对象、测试版本及删除标记清理成功；报告不额外推断未检查的未来对象状态。
- 该桶继续作为隔离测试桶使用，不得接入生产证据或存放重要数据。

## 7. 对 T-0018 定案的剩余工作

1. 2MiB 需求差异已通过“客户端 2MiB → 后端私有临时文件聚合 → 服务端 5MiB S3 Multipart”双层方案实现；本地代码与构建证据见 [`t0018-double-layer-upload-verification-2026-12-18.md`](./t0018-double-layer-upload-verification-2026-12-18.md)，真实微信设备与 ROS 联调仍待验收。
2. 使用独立实例级高权凭证补做绕过矩阵；凭证仍不得入库或进入聊天。
3. 获取实例套餐、用量和实际账单，按统一业务量核算存储、请求和下行流量成本。
4. 待阿里云对象级 Object Worm 邀测可用后，按同一矩阵完成对照测试。
5. 汇总两家能力、成本、SDK 成熟度和运维风险，形成最终 ADR／选型报告后再申请 T-0018 关单。

## 8. 当前结论

**雨云 ROS 已通过本项目最核心的 Legal Hold → COMPLIANCE Retention → 到期受控删除技术链路，且测试清理完整。**

2MiB 直接分片限制已形成双层工程方案并完成本地验证；长期年限和实例级高权未覆盖、实际成本与阿里云对照未完成。因此当前只能判定为“ROS 单项技术 PoC 通过”，不能提前写成“T-0018 选型完成”。

---

## 9. 后续补证（2026-12-19）

- 实例级高权矩阵已补做：直接版本删除、COMPLIANCE 绕过与缩短 Retention 均被阻断；实例级密钥可显式 Legal Hold OFF，已按 break-glass 管理边界记录。见 [`t0018-rainyun-ros-instance-privilege-verification-2026-12-19.md`](./t0018-rainyun-ros-instance-privilege-verification-2026-12-19.md)。
- 公开套餐分档成本模型已完成，见 [`t0018-rainyun-ros-cost-estimate-2026-12-18.md`](./t0018-rainyun-ros-cost-estimate-2026-12-18.md)；主站额外快照请求返回 HTTP 403，不作为看板成本估算的阻断条件。
- 项目负责人已拍板一期锁定雨云 ROS 并豁免阿里云对照，供应商选择与路径增订见 `docs/03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md`。
- 上述补证不追溯改写本报告当时的局限声明；3 年／5 年及 Legal Hold 无限期仍以官方书面确认为准。
