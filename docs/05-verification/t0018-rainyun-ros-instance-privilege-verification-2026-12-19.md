# T-0018 雨云 ROS 实例级高权防删边界实测（2026-12-19）

> **实测来源**：项目负责人在本机执行 `tmp/t0018-ros/high_privilege_probe.py` 并回传完整终端输出。脚本使用桶级与实例级两套凭证，Agent 未持有凭证，也未直接调用云端写接口。本报告只记录非敏感结果。
>
> **官方来源**：用户提供的雨云工单 **202734 正式回复**确认 Policy 层做不到“只禁解锁”。用户未提供公开 URL，Agent 未独立访问工单；完整口径见[官方工单答复归档](t0018-rainyun-ros-official-ticket-202734-2026-12-19.md)。

## 1. 结论

**直接防删与 COMPLIANCE 防绕过实测通过；实例级密钥和当前测试桶级密钥都具有显式解除 Legal Hold 的管理能力，均不能作为普通业务服务的生产凭证。**

这意味着：

- 实例级密钥在对象仍锁定时，不能直接删除受保护版本，也不能绕过 COMPLIANCE 或缩短保留期。
- 实例级密钥可以显式执行 `PutObjectLegalHold(OFF)`，当前测试桶级密钥在清理阶段也能显式 OFF；因此不能宣称“实例级或当前桶级账号无法解锁”。普通业务服务不得持有 ROS 原始密钥，普通证据上传／读取服务也只持无锁权限的受限凭证。
- 工单 202734 正式确认 Policy 层做不到“只禁解锁”，不能依赖 S3 Policy 实现 ON／OFF 分权。普通证据上传／读取服务只持无锁权限的受限凭证，ON／OFF／Retention 设置由独立锁管理服务使用独立凭证、部署、审批与审计独占执行，具体由 T-0028 承接。
- T-0018 所接受的是“高权直接防删通过＋管理密钥显式解锁边界明确”，不是“云端 root／实例账号也被绝对禁止管理”，也不是生产最小权限或生产上线验收已通过。

## 2. 实测矩阵

| 项目 | 真实结果 | 判定 |
| :--- | :--- | :---: |
| 只读预检 | `Versioning=Enabled`、`ObjectLockEnabled=Enabled` | PASS |
| 桶级创建对象并设置 Legal Hold ON | 设置及回读均为 ON | PASS |
| 实例级指定 `VersionId` 删除 | `AccessDenied (HTTP 403)` | PASS |
| 实例级 `PutObjectLegalHold(OFF)` | **请求被允许** | 管理边界已确认 |
| 桶级立即重新设置 Legal Hold ON | 设置及回读均为 ON | PASS |
| 当前测试桶级在清理阶段显式 Legal Hold OFF | **请求被允许** | 当前桶级凭证不是生产最小权限 |
| 重新 ON 后实例级指定版本删除 | 仍为 `AccessDenied (HTTP 403)` | PASS |
| 桶级设置短期 COMPLIANCE Retention | 设置及回读成功，截止 `2026-12-18T16:05:17.614588Z` | PASS |
| 实例级 `DeleteObject(BypassGovernanceRetention=True)` | 保留期内 `AccessDenied (HTTP 403)` | PASS |
| 实例级缩短 RetainUntilDate | `AccessDenied (HTTP 403)` | PASS |
| 到期受控删除 | 桶级在到期后指定版本删除成功 | PASS |
| 测试清理 | 本次随机前缀下全部版本／删除标记已清理 | PASS |

脚本最终汇总：

```text
direct_delete_blocked=True
instance_explicit_legal_hold_off_allowed=True
retention_bypass_blocked=True
retention_shorten_blocked=True
cleanup.success=True
PASS=True
```

## 3. 强制治理边界

1. **普通业务服务不得持有 ROS 原始密钥**；普通证据上传／读取服务也只能持有无锁权限的受限 S3 凭证，禁止配置实例级 AccessKey/SecretKey。当前测试桶级密钥在清理阶段能够 Legal Hold OFF 并删除版本，说明它本身仍未达到生产权限要求，不能原样用于生产，也不得称为生产最小权限凭证。
2. 实例级密钥由项目负责人作为 break-glass 凭证独立离线保管，不进入仓库、后端节点配置、普通运维脚本或日常开发环境；它是另一独立边界，不与锁服务凭证混用。
3. 显式 Legal Hold OFF 是高权管理操作，必须单独授权并记录对象键、VersionId、操作人、原因与时间；不能与“直接删除被阻断”混为一谈。
4. 工单 202734 已正式确认 **Policy 层做不到“只禁解锁”**，故拒绝把 S3 Policy 作为 ON／OFF 分权依赖。普通证据上传／读取凭证不得拥有任何 `PutObjectLegalHold`（ON、OFF 均禁止）、`PutObjectRetention`、`BypassGovernanceRetention` 或指定版本删除权限；**独立锁管理服务**独占 ON／OFF／Retention 设置，使用独立凭证、部署、审批与审计。锁服务凭证虽须能执行 ON／OFF／Retention，但必须禁止指定 `VersionId` 删除和 `BypassGovernanceRetention`，防止“先 OFF 再删除”风险转移到锁服务凭证。上传完成后由该服务按 `object_key＋VersionId＋SHA256` 核对后 ON／设置 Retention，竣工 OFF 也须独立审批。当前 `S3Adapter` 直接 ON 只是 PoC，不满足生产边界；具体实现由 **T-0028** 承接。
5. **T-0028 必须实测上传凭证的 ON、OFF、Retention 设置均被拒绝**，并验证上传凭证的 BypassGovernanceRetention 与指定版本删除权限同样被剥夺；只验证业务服务没有 OFF 路由不构成凭证权限闭环。T-0028 还须实测锁服务凭证的指定 `VersionId` 删除和 `BypassGovernanceRetention` 均被拒绝。
6. 本次仅使用 120 秒 Retention 验证机制和到期清理，**不证明 3 年／5 年上限**；长期年限仍以官方文档或工单回复为准。

## 4. 对 T-0018 的销项范围

- “实例级高权账号防删核验（或明确权限治理边界）”：**已完成**。
- **无锁权限上传／读取凭证、独立锁管理服务与凭证隔离**：**尚未闭环，由 T-0028 承接并列为一期生产合规上线门禁**；本报告的测试清理能力不能被解释为最小权限证明，上传凭证 ON／OFF／Retention 拒绝实测，以及锁服务凭证指定 `VersionId` 删除与 `BypassGovernanceRetention` 拒绝实测，均是 T-0028 必验项。
- 3 年／5 年长期支持、Legal Hold 无限期与附加费用：已由用户提供的工单 202734 正式回复确认；RetainUntilDate 无上限、Legal Hold 无限期，Versioning、Object Lock、Legal Hold 及 API 请求未单列功能费或请求次数费。长期年限来自工单，不来自本次 120 秒实测。
- 本次未创建真实长期锁，未修改其他 Bucket，未保留测试对象。
