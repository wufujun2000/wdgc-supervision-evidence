# T-0018 雨云 ROS 一期供应商最终选型报告（2026-12-19）

## 1. 定案摘要

**一期对象存储供应商锁定雨云 ROS，项目负责人已豁免阿里云 OSS 对照采购与测试。T-0018 的供应商选型范围可以定案。**

定案依据由真实 ROS 能力与上传链路实测、公开原价成本模型、用户提供工单 202734 正式回复共同组成。长期保留年限与费用、GiB 单位以工单为证据；API 与权限行为以短期实测为证据，两类证据不互相替代。

本定案不等于生产上线验收通过：无锁权限证据上传／读取凭证、独立锁管理服务与凭证隔离仍由 **T-0028** 承接，是一期生产合规上线门禁；**T-0027** 仅跟踪产品 PRD 同步，仍待产品团队接手，不阻断 T-0018 选型定案。

## 2. 能力与成本结论

- **对象保护**：真实 ROS 短期实测已覆盖 Versioning、Object Lock、Legal Hold、COMPLIANCE Retention；直接删除受保护版本、COMPLIANCE 绕过与缩短保留期被阻断。
- **长期口径**：工单 202734 正式答复 RetainUntilDate 保留期限无上限、Legal Hold 无限期。未创建真实 3 年／5 年测试锁，短期实测只证明机制行为。
- **上传链路**：真实 FastAPI／SQLite／ROS 链路验证 20/20 PASS；客户端 2MiB 分片与后端到 ROS 不小于 5MiB（末片除外）的 Multipart 分层成立。
- **计费口径**：工单确认只收存储空间与流量，Versioning、Object Lock、Legal Hold 及 API 请求未单列功能费或请求次数费；套餐字段为 GiB，1T＝1024GiB，超出单价同为元/GiB。
- **成本测算**：统一 GiB 公式已覆盖公开页宁波 `cn-nb1` 与十堰 `cn-sy1` 的 50／100／1024GiB 存储和 50／100／200GiB 月下载组合。1024GiB 存储且下载不超过 200GiB 时，两区域最低公开套餐预算均为存储优先 1T＋250G，**99 元/月、1,188 元/年**；其他分档及并列最优方案见成本报告。上述数字只是公开套餐最低预算，**不是当前真实测试 Endpoint 所在 `cn-nb2` 实例的账单或采购审批价**，不假定 `cn-nb2` 与 `cn-nb1` 同价；`cn-nb2` 及正式生产区域须以实际控制台报价复核，当前未采集其实际套餐或账单。

## 3. 高权与生产权限边界

实例级和当前测试桶级密钥均能显式 Legal Hold OFF；实例级直接删除、COMPLIANCE 绕过及缩短 RetainUntilDate 的实测阻断，不能消除“先 OFF 再删除”的管理风险。工单 202734 又确认 Policy 层做不到“只禁解锁”，因此：

- 拒绝依赖 S3 Policy 实现 ON／OFF 分权；当前应用或测试凭证不得称为生产最小权限，当前 `S3Adapter` 直接 ON 只是 PoC，不满足生产边界。
- 普通业务服务不得持有 ROS 原始密钥；普通证据上传／读取服务只持无锁权限的受限 S3 凭证，不得拥有任何 `PutObjectLegalHold`（ON、OFF 均禁止）、`PutObjectRetention`、`BypassGovernanceRetention` 或指定版本删除权限。
- **独立锁管理服务独占 ON／OFF／Retention 设置**，使用独立凭证、独立部署、审批与审计。其凭证虽须能执行 ON／OFF／Retention，但必须禁止指定 `VersionId` 删除和 `BypassGovernanceRetention`，防止“先 OFF 再删除”风险转移到锁服务凭证。上传完成后由该服务按 `object_key＋VersionId＋SHA256` 核对后 ON／设置 Retention，竣工 OFF 也须独立审批。
- T-0028 必须实测上传凭证的 ON、OFF、Retention 设置均被拒绝，并验证上传凭证的 BypassGovernanceRetention 与指定版本删除权限被剥夺；只验证业务服务没有 OFF 路由不构成凭证权限闭环。T-0028 还须实测锁服务凭证的指定 `VersionId` 删除和 `BypassGovernanceRetention` 均被拒绝。实例级 break-glass 由负责人独立保管，是另一独立边界，不与锁服务凭证混用。T-0028 未完成前，不得宣称生产权限闭环或一期生产合规上线验收通过。

## 4. B304 物理／逻辑解决定案

- B304 保留既有六段相对路径和全部业务校验，语义为业务逻辑归档路径，用于检索、展示及证据包导出。
- 云端物理对象键由服务端生成纯 ASCII 不可变键 `evidence/{tenant_id}/{project_id}/{session_uuid}{ext}`，不直接使用中文 B304。
- 媒体记录同时保存 B304、`object_key`、`VersionId` 与 SHA256；预签名访问使用物理键，导出按 B304 组织目录。
- 该决定不改变 B001～B304 的 24 字段集合。本次官方答复不改变协同仓 RULE-03 的 B304 契约。

## 5. 证据索引

| 证据主题 | 文档 | 证明范围 |
| :--- | :--- | :--- |
| 对象锁基础能力 | [`t0018-rainyun-ros-object-lock-verification-2026-12-18.md`](t0018-rainyun-ros-object-lock-verification-2026-12-18.md) | 真实 ROS 短期对象锁机制，不证明长期年限 |
| 双层分片真实链路 | [`t0018-real-ros-e2e-verification-2026-12-18.md`](t0018-real-ros-e2e-verification-2026-12-18.md) | 真实后端与 ROS 上传链路 |
| 高权边界 | [`t0018-rainyun-ros-instance-privilege-verification-2026-12-19.md`](t0018-rainyun-ros-instance-privilege-verification-2026-12-19.md) | 实例级／当前测试桶级 OFF 能力与删除、绕过、缩短阻断 |
| 官方长期、费用与 GiB 口径 | [`t0018-rainyun-ros-official-ticket-202734-2026-12-19.md`](t0018-rainyun-ros-official-ticket-202734-2026-12-19.md) | 用户提供工单 202734 正式回复；Agent 未独立访问工单 |
| 分档成本 | [`t0018-rainyun-ros-cost-estimate-2026-12-18.md`](t0018-rainyun-ros-cost-estimate-2026-12-18.md) | 宁波／十堰公开原价预算模型，不是实际账单 |
| 架构决策 | [`ADR-004-rainyun-ros-storage-and-key-layout.md`](../03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md) | 供应商、两段式对象锁、B304 解耦与生产权限边界 |

## 6. 开放边界与关单建议

| 工作项 | 当前定位 | 对 T-0018 的关系 |
| :--- | :--- | :--- |
| T-0028 | 无锁权限上传／读取凭证、独立锁管理服务、独立凭证与部署、审批审计，以及上传凭证 ON／OFF／Retention 拒绝实测和锁服务凭证指定 `VersionId` 删除、`BypassGovernanceRetention` 拒绝实测；**未完成** | 一期生产合规上线门禁，不影响本次供应商选型证据定案 |
| T-0027 | 产品 PRD 同步；**仍待产品团队接手，未完成** | 仅跟踪文档同步，不阻断 T-0018 选型定案 |

**建议**：T-0018 可转项目负责人确认关闭，关闭范围为“一期雨云 ROS 供应商选型、官方口径归档、成本模型及既有实测证据整理”。不得把该关闭解释为 T-0028、T-0027 已完成，或生产上线验收已通过。
