# T-0018 雨云 ROS 实例级高权防删边界实测（2026-12-19）

> **证据来源**：项目负责人在本机执行 `tmp/t0018-ros/high_privilege_probe.py` 并回传完整终端输出。脚本使用桶级与实例级两套凭证，Agent 未持有凭证，也未直接调用云端写接口。本报告只记录非敏感结果。

## 1. 结论

**直接防删与 COMPLIANCE 防绕过实测通过；实例级密钥具有显式解除 Legal Hold 的管理能力，必须按 break-glass 高权凭证治理。**

这意味着：

- 实例级密钥在对象仍锁定时，不能直接删除受保护版本，也不能绕过 COMPLIANCE 或缩短保留期。
- 实例级密钥可以显式执行 `PutObjectLegalHold(OFF)`，因此不能宣称“实例级账号也无法解锁”。日常应用不得使用实例级密钥。
- T-0018 所接受的是“高权直接防删通过＋管理密钥显式解锁边界明确”，不是“云端 root/实例账号也被绝对禁止管理”。

## 2. 实测矩阵

| 项目 | 真实结果 | 判定 |
| :--- | :--- | :---: |
| 只读预检 | `Versioning=Enabled`、`ObjectLockEnabled=Enabled` | PASS |
| 桶级创建对象并设置 Legal Hold ON | 设置及回读均为 ON | PASS |
| 实例级指定 `VersionId` 删除 | `AccessDenied (HTTP 403)` | PASS |
| 实例级 `PutObjectLegalHold(OFF)` | **请求被允许** | 管理边界已确认 |
| 桶级立即重新设置 Legal Hold ON | 设置及回读均为 ON | PASS |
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

1. **应用只允许使用经权限收敛的桶级最小权限密钥**，禁止配置实例级 AccessKey/SecretKey。当前测试桶级密钥在清理阶段能够 Legal Hold OFF 并删除版本，说明它本身仍未达到生产最小权限要求，不能原样用于生产。
2. 实例级密钥由项目负责人作为 break-glass 凭证离线保管，不进入仓库、后端节点配置、普通运维脚本或日常开发环境。
3. 显式 Legal Hold OFF 是高权管理操作，必须单独授权并记录对象键、VersionId、操作人、原因与时间；不能与“直接删除被阻断”混为一谈。
4. 后续向雨云确认桶级密钥能否通过 S3 Policy 禁止 Legal Hold OFF、指定版本删除、COMPLIANCE 绕过和缩短 Retention，同时保留上传、读取和设锁能力；若无法可靠区分 ON/OFF，日常上传服务不得持有锁管理密钥，须由独立受控锁管理服务按固化／竣工状态机执行。
5. 本次仅使用 120 秒 Retention 验证机制和到期清理，**不证明 3 年／5 年上限**；长期年限仍以官方文档或工单回复为准。

## 4. 对 T-0018 的销项范围

- “实例级高权账号防删核验（或明确权限治理边界）”：**已完成**。
- “生产桶级应用密钥权限收敛”：**尚未闭环，列为上线门禁**；本报告的测试清理能力不能被解释为最小权限证明。
- 3 年／5 年长期支持、Legal Hold 无限期与附加费用：仍待雨云官方书面确认。
- 本次未创建真实长期锁，未修改其他 Bucket，未保留测试对象。
