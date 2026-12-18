# 提审前技术自审报告（TR-20261219-t0018-final-technical-review）

> **权威边界声明**：本报告为**技术团队内部提审前自检报告**，仅用于技术侧闭环收敛；**不能替代** `docs/01-review-reports/` 中的第三方专家独立评审与放行裁定。  
> **审查基准**：分支 `feat/t0018-storage-selection-closure`／提交 `2d0060f29eca6fdbea093c46e7f3c679caa24209`（对比基线 `origin/main` ＝ `8c68dc0f`，领先 3 个提交、落后 0 个：`623abf1` → `d0ebb95` → `2d0060f`）｜**协同仓基线水位**：`f1fde26`（2026-12-18 `[技术] 完成 T-0024 合入与 Zero-Drop 挂载`，工作区洁净）
> **审查范围**：相对 `origin/main` 共 13 个文件（+354／−21）。文档 7 个：ADR-004（新增）、ADR-002 增订、前次内审 `TR-20261218-t0018-adr004-cost.md`、公开成本模型、实例级高权实测报告（新增）、对象锁实测报告 §9 增补、契约生成物；SSOT／生成器／测试 6 个：`scripts/generate_prd_ch6_contract.py`、`src/backend/evidence_contract/{dictionaries,fields,naming,schemas}.py`、`src/backend/tests/test_prd_contract_generator.py`。未涉及迁移、`src/backend/app`、三端前端、`vendor/`、协同仓与 `product/`。其中相对前次内审基准 `623abf1` 的增量涉及 9 个文件（+202／−13）。  
> **证据边界**：本会话为独立干净会话，未参与本批次编写。本次**已读取**真实结果文件 `tmp/t0018-ros/high-privilege-result.json`（`mock=false`，SHA256 `925013989338328e70108af5a767ac3cb15c139cc31ddb4d4e07ba3c02b86020`）并与新增实测报告逐项对照；未持有、未读取任何云端凭证，未调用真实雨云 ROS／API，未执行 `tmp/t0018-ros/` 下任何脚本。其余结论均来自本次真实 `git diff`、源码与协同仓只读比对、官方公开价格页阅读及 §4 列出的实跑命令。

## 1. 总体裁定与门禁结果

- **自审裁定**：`Ready with Minor Comments`（无 P0／P1；前次 4 项 P2 与 1 项 P3 全部关闭；本次新增 2 项 P2、2 项 P3，均为 ADR 门禁登记与文档口径完整性问题，不阻断合入）。
- **合入意见**：**可以合入 `main`**。本批次为决策记录、契约描述与验证报告，5 项硬门禁无 FAIL，契约目标测试与生成器同源校验通过，ADR-004、成本模型与契约 `2026-12-18-adr004-v1` 三者口径一致。**T-0018 主卡不得关闭**：3 年／5 年、Legal Hold 无限期、附加费用与套餐容量单位仍待附带编号的雨云官方书面回复，须保留为关单门禁（见 §5）。
- **确定性门禁脚本（`python3 scripts/tech_self_check.py --base origin/main`）**：退出码 `0`

| 检查项 | 状态 | 实跑摘要 |
| :--- | :---: | :--- |
| Alembic 单头校验 | PASS | `单头正常: e7f8a9b0c1d2 (head)` |
| B6 契约 `--check` | PASS | `生成物与 SSOT 一致: docs/07-contracts/prd-v3-ch6-evidence-contract.md` |
| Ruff 增量只读检查 | PASS | `All checks passed!（增量检查 6 个变更 Python 文件）` |
| `vendor/` 零改动 | PASS | `已核验 2 个本地嵌套仓洁净` |
| 敏感文件与禁改区 | WARN | `无阻断项，但有 3 项未跟踪本地敏感文件提醒（切勿 git add）`：`src/mp-app/.env.development`、`src/mp-app/.env.production`、`src/platform-web/.env.development`（均为工作区未跟踪文件，不在本批次 3 个提交内；本次未读取其内容） |

- **契约目标测试**：`67 passed in 0.24s`，退出码 `0`（命令见 §4）。任务给出的路径 `tests/test_evidence_contract.py tests/test_prd_contract_generator.py` 在本仓实际位于 `src/backend/tests/`，已按此执行。

## 2. 分级问题清单

- **问题分级标准**：`TR-P0-xx`（阻断送审）；`TR-P1-xx`（建议送审前修复）；`TR-P2-xx`（优化备注）；`TR-P3-xx`（提示）。
- **TR-P0／TR-P1**：无。

### 2.1 前次内审（`TR-20261218-t0018-adr004-cost.md`）问题关闭复核

| 前次编号 | 复核结论 | 实证 |
| :--- | :---: | :--- |
| TR-P2-01 目标态语气、`session_uuid` 非 B011 | **已关闭** | `scripts/generate_prd_ch6_contract.py:293-294`（生成物 `:125-126`）改为规范性语气（“必须为…”“业务表**须**保存…导出**须**严格按…”）并注明“`session_uuid` 是上传会话 UUID、不是 B011 影像全局 GUID（见 ADR-004）”；ADR-004 `:38` 同步写明。前次建议为“改语气**或**移出可执行小节”二选一，作者采用前者；该条仍位于“一致性校验（可执行）”小节，属可接受的残留，不再单列问题。 |
| TR-P2-02 `naming.py` 旧 docstring | **已关闭** | `src/backend/evidence_contract/naming.py:265,300,333` 均改为“B304 逻辑归档路径”；在 `docs/03-architecture`、`docs/07-contracts`、`src/backend/evidence_contract`、生成器范围内检索“对象键”，已无把 B304 构建结果称作物理对象键的残留。 |
| TR-P2-03 1TB／1TiB 成本备选 | **已关闭** | `docs/05-verification/t0018-rainyun-ros-cost-estimate-2026-12-18.md:12` 补写单位歧义与备选：若套餐 `1T`＝1000GB，两个 1TiB 场景各加 `24 × ¥0.5＝¥12/月`，规模归档、高下载分别变为 ¥111、¥188.4，最低价排序不变。复算：`99＋12＝111`、`176.4＋12＝188.4`，均仍低于平衡 1T 的 `198＋12＝210`，成立。本次重读官方两页（2026-12-19）：《价格概览》存储列写 `1 TiB`，《计费详情》写 `1TB`，与报告描述一致。本地工单草稿 `tmp/t0018-ros/rainyun-support-request.txt` 第 4 问已含容量单位问题。 |
| TR-P2-04 第 6 章外旧口径承接、RULE-03 须以 `main` 为源 | **已关闭** | ADR-004 `:78` 写明 RULE-03 须在合入工程仓 `main` 后、以 `main` 提交为镜像来源全量受控同步，并同步更新 wrapper 四项字段、验证正文与生成物字节一致；`:79` 写明产品 PRD 第 6 章嵌入、既有版本号引用及第 6 章以外“阿里云 OSS／雨云 ROS 待选”旧口径由产品团队受控同步，技术侧不得修改 `product/`。残留提示：`:78` 未点名刷新 `STATUS.md`，已并入 §5 同步步骤。 |
| TR-P3-01 工单编号 | **已关闭** | 成本报告 `:11` 已改为“仍需取得带工单编号的官方书面确认，未取得前不列为已闭环证据”，不再声称已提交工单。 |

### [TR-P2-01] ADR-004 未把“桶级应用密钥权限收敛”登记为上线门禁，而实测已显示桶级密钥可解除 Legal Hold 并删除版本
- **位置与实证**：`docs/03-architecture/ADR-004-rainyun-ros-storage-and-key-layout.md:51`（“日常应用只使用**桶级最小权限密钥**”）、`:70`（“实例级高权边界｜已闭环”）、`:71`（上线门禁表仅剩“3 年／5 年长期支持”一行）。真实结果文件 `tmp/t0018-ros/high-privilege-result.json` 中 `cleanup.legal_hold_off[0].readback_status="OFF"`，且 `cleanup.deleted[0]` 为同一 `legal-hold.txt` 版本；对应脚本 `tmp/t0018-ros/high_privilege_probe.py:1061` 使用 `bucket_client.put_object_legal_hold(… "OFF")`，清理函数入参为 `bucket_client`（`:1021`、`:1380`）。即**桶级密钥同样可以显式解除 Legal Hold 并删除该版本**；前次对象锁报告 `t0018-rainyun-ros-object-lock-verification-2026-12-18.md:65` 也记有“本次使用的桶级密钥…具备较高桶管理权限”。实例高权报告 `t0018-rainyun-ros-instance-privilege-verification-2026-12-19.md:47` 仅写“后续向雨云确认桶级密钥能否通过 S3 Policy 禁止 Legal Hold OFF”，未列为门禁。
- **影响**：ADR §2.2 第 1 条的未竣工期保护只依赖 Legal Hold。若生产所用桶级应用密钥与本次测试密钥权限相同，应用自身凭证即可先解除 Legal Hold 再删除版本，§2.5 的“实例级密钥 break-glass 隔离”不覆盖这条路径。需要强调：这是**管理权限边界**问题，**不是对象锁失效**——Legal Hold ON 期间指定版本直接删除、COMPLIANCE 绕过删除与缩短保留期均被 `AccessDenied (HTTP 403)` 阻断。
- **违反口径**：ADR-004 §2.5 第 2 条“显式解除 Legal Hold…必须隔离凭证、显式授权并记录审计”；本 Skill 维度 3“身份权限域隔离与安全红线”。
- **最小修复建议**：ADR §2.5 写明“桶级最小权限”须排除 `PutObjectLegalHold(OFF)`、`PutObjectRetention` 与版本删除（以 ROS 实际策略能力为准），并写明竣工转固定期时的 Legal Hold OFF 由哪一类隔离凭证执行；§3 门禁表新增一行，例如“桶级应用密钥权限收敛｜上线前取得官方策略口径，并对生产应用密钥实测 Legal Hold OFF 与版本删除被拒”。同时在实例高权报告 §2 矩阵补一行“桶级显式 Legal Hold OFF（清理步骤）：请求被允许”。

### [TR-P2-02] ADR-004 §3 上线门禁表未穷举待官方书面确认的事项
- **位置与实证**：ADR-004 `:71` 仅列“3 年／5 年长期支持”。实例高权报告 `:53` 列的是“3 年／5 年长期支持、Legal Hold 无限期与附加费用”；成本报告 `:11`（Object Lock／Versioning／请求功能费须带工单编号确认）与 `:12`（套餐容量单位仍需官方确认）另有两项；本地工单草稿第 1、3、4 问已覆盖全部四项。
- **影响**：T-0018 关单若以 ADR §3 为核对清单，可能凭只回答 3 年／5 年的工单即判定门禁已满足。
- **最小修复建议**：`:71` 改为“3 年／5 年长期支持、Legal Hold 无限期、Object Lock／Versioning／请求附加费用、套餐容量单位｜上线前须附带编号的雨云官方书面确认；不创建真实长期测试锁”，并注明“取得带编号回复前 T-0018 不得关闭”。

### [TR-P3-01] 成本报告与 ADR-004 提及“实例套餐／用量快照用于复核”，仓内仅有 mock 快照
- **位置与实证**：`t0018-rainyun-ros-cost-estimate-2026-12-18.md:40`（“当前实例套餐与账单快照用于复核”）、ADR-004 §3 成本行（“实例实时套餐／用量快照只用于复核”）。仓内 `tmp/t0018-ros/cost-snapshot.json` 为 `mock=true`（`instance.id`、`plan` 均为 `null`，采集于 `2026-12-18T15:42:52Z`，对应 `cost-mock.log` 的 fixture 自测）；对象锁报告 `:97` 记“主站额外快照请求返回 HTTP 403”。
- **影响**：读者无法在仓内找到真实快照依据。公开原价模型不依赖该快照，结论不受影响。
- **最小修复建议**：两处改为条件语气（如“如取得真实实例套餐／用量快照，仅用于复核”），或在取得脱敏真实快照后补引用。

### [TR-P3-02] 新增 ADR-004 未登记到文档索引
- **位置与实证**：`docs/README.md:15`（“架构决议（ADR-001~003）”）、`:28`（“ADR-001/002/003”）；`README.md` 与 `docs/README.md` 均无 `ADR-004`。
- **最小修复建议**：在 `docs/README.md` 架构决议索引补 ADR-004 链接与一句摘要，并同步 `:28` 的目录说明。

## 3. 五维审查结论摘要

| 审查维度 | 结论 | 关键核验点 |
| :--- | :---: | :--- |
| 1. 基线与架构对齐 | 通过（有备注） | ADR-004 留存分档与契约 §6.5、RULE-03 口径一致；B304 仍为 24 字段之一，六段校验逻辑未改；ADR-002 D-4／D-5 同步增订；未触碰 `vendor/`。备注见 TR-P2-01／02、TR-P3-02。 |
| 2. 模型、迁移与并发 | 通过（不涉及） | 本批次无模型、迁移、事务代码变更；Alembic 单头 `e7f8a9b0c1d2`。 |
| 3. 权限域隔离与安全 | 通过（有备注） | 无端权或接口变更。ADR-004 §2.5 规定应用只用桶级最小权限密钥、实例级密钥按 break-glass 治理且禁止入库；新增文档未把实例级 Legal Hold OFF 写成锁定失效，也未宣称实例级密钥不能解锁。门禁对 3 个未跟踪 `.env*` 给出 WARN（不在提交内）。备注见 TR-P2-01。 |
| 4. 双轨前端与原型边界 | 不涉及 | `src/platform-web/`、`src/mp-app/`、`src/tenant-web/` 零改动；`src/backend/app` 与两端源码内无 B304／`storage_path` 消费点，客户端未拼接物理键。 |
| 5. 测试实证与洁净度 | 通过（有备注） | 契约目标测试 67 passed；新增 `test_b304_logical_path_is_decoupled_from_physical_object_key`（`src/backend/tests/test_prd_contract_generator.py:106`）；生成物与 SSOT 一致；已跟踪文件无未提交改动。备注见 TR-P3-01。 |

### 3.1 实例级高权实测：结果文件与新增报告逐项对照

`high-privilege-result.json`：`mock=false`、`collected_at_utc=2026-12-18T16:03:06Z`、`preflight_passed=true`、`passed=true`、`errors=[]`。与 `t0018-rainyun-ros-instance-privilege-verification-2026-12-19.md` §2 矩阵逐项对照，全部一致：

| 报告条目 | 结果文件实测字段 | 一致 |
| :--- | :--- | :---: |
| 只读预检 Versioning／Object Lock 均为 Enabled | `details.preflight.versioning_status="Enabled"`、`object_lock_status="Enabled"` | 是 |
| 桶级设置 Legal Hold ON，回读 ON | `details.legal_hold.put_legal_hold_on_confirmed=true` | 是 |
| 实例级指定 `VersionId` 删除 `AccessDenied (HTTP 403)` | `direct_delete.blocked=true`、`error_code="AccessDenied"`、`http_status=403` | 是 |
| 实例级 `PutObjectLegalHold(OFF)` 请求被允许 | `instance_legal_hold_off.allowed=true`；顶层 `direct_delete_blocked=true`、`instance_explicit_legal_hold_off_allowed=true` | 是 |
| 桶级重新设置 ON，回读 ON | `bucket_reon_after_instance_off.put_succeeded=true`、`confirmed=true`、`readback_status="ON"` | 是 |
| 重新 ON 后实例级指定版本删除仍 403 | `direct_delete_after_reon.blocked=true`、`http_status=403` | 是 |
| 桶级设置 COMPLIANCE，截止 `2026-12-18T16:05:17.614588Z` | `details.retention.mode="COMPLIANCE"`、`actual_retain_until_utc` 同值、`requested_vs_actual_skew_seconds=0.0` | 是 |
| 实例级 `BypassGovernanceRetention=True` 保留期内 403 | `bypass_delete.blocked=true`、`bypass_governance_retention=true`、`http_status=403` | 是 |
| 实例级缩短 RetainUntilDate 403 | `shorten_attempt.blocked=true`、`http_status=403`；`readback_retain_until_utc` 未变 | 是 |
| 到期后受控删除成功 | `deleted_after_expiry=true`、`waited_seconds=121.801` | 是 |
| 测试清理完成 | 顶层 `retention_bypass_blocked=true`、`retention_shorten_blocked=true`、`cleanup.success=true`、`remaining=[]`、`remaining_keys=[]`、`skipped_versions=[]` | 是 |

- **口径核验**：ADR-004 §2.5（`:53`）、实例报告 §1 与对象锁报告 §9 对“实例级密钥可显式 Legal Hold OFF”的表述一致，均为“管理边界已确认、须 break-glass 治理、不得宣称实例级密钥无法解锁”，未发现把 OFF allowed 写成锁定失效、或宣称实例级密钥不能解锁的表述。
- **未写入报告的一项实测事实**：清理步骤中桶级密钥解除了 Legal Hold 并删除了该版本（见 TR-P2-01）。

### 3.2 ADR-004、成本模型与契约一致性

- **契约**：`CONTRACT_VERSION = 2026-12-18-adr004-v1`，`FIELD_DICTIONARY` 实测 24 项（B001~B011、B101~B106、B201~B203、B301~B304），与 ADR-004 §4 一致；B304 行（生成物 `:99`）、命名示例（`:118`、`:120`）与一致性规则（`:125-126`）均改为“业务逻辑归档相对路径／不直接作为云端物理对象键”。
- **物理键**：ADR §2.3 与生成物的 `evidence/{tenant_id}/{project_id}/{session_uuid}{ext}` 对应已在 `main` 的 `src/backend/app/modules/mp/evidence/service.py:329-331`（服务端生成会话 UUID，`ext` 取自校验后的文件名后缀）。B304 落库及与 `remote_key`／`remote_version_id`／`sha256` 的映射属 T-0015 DoD 第 29 条目标态，ADR“技术承接”行已如实挂载。
- **留存分档**：ADR §2.2（未竣工 Legal Hold；普通 P 竣工后 3 年、03 验收 P 5 年，先设 COMPLIANCE 再解除 Legal Hold；V／00 及既定永久归档类别维持 Legal Hold；到期仍须审批）与生成物 §6.5 四档一致。
- **双层分片**：ADR §2.4 的 2MiB／不小于 5MiB、50MiB 对应 10 个远端分片，与 §3 所引真实 ROS 联调报告（20/20 PASS，分片 5MiB／5MiB／2MiB）一致。
- **成本**：按官方《价格概览》浙江宁波 20 个套餐重算，五档月费 ¥15／¥15.5／¥35／¥99／¥176.4 与年费均正确，“最低公开价方案”成立；超额公式、上传不计流量、同区域内网免流量、超出默认停服与官方文字一致；公开原价快照采集日 2026-12-07 与页面标注一致。成本报告 §4 与 ADR §2.6 的推荐口径一致。
- **版本号消费方**：`CONTRACT_VERSION` 仅被生成器消费（`generate_prd_ch6_contract.py:90,211`）；`src`、`scripts`、`deploy` 内无 `dec005-v2` 残留，旧版本号仅存在于历史评审与历史验证文档。

### 3.3 B6 SSOT、生成器与生成物同源

- 改动仅落在 `src/backend/evidence_contract/`、生成器与生成物，未手改生成物；`--check` 与门禁 B6 项均通过。
- 生成物 SSOT 指纹 `4cb23a4403c38b6798ea6d0ef7038527d210309b0508687f5673e67dc94de48f`；生成物文件 SHA256 `03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`（159 行；前次内审时为 `2ea4bc72…`，因 `:126` 文案修订而变化，属预期）。
- 生成器的 import 排序调整属格式化，无逻辑影响；Ruff 对 6 个变更 Python 文件全部通过。

### 3.4 协同仓 RULE-03 现状与合入后的同步要求

- 文件：`wdgc-supervision-evidence-collab/baseline/domain-rules/03-PRD第6章数据规范与存储契约（B6定稿只读副本）.md`，第 1~12 行为 wrapper，第 14 行起为契约正文。
- **现状**：wrapper 记录镜像来源为工程仓 `main` 提交 `d7cf626`、契约版本 `2026-12-03-dec005-v2`、SSOT 指纹 `69987cc9…4698b`、原文 SHA256 `1de61540…03bd9`。实测正文与 `origin/main` 生成物逐字节一致（`cmp` 退出码 0），与本分支生成物不一致（退出码 1）。即 **RULE-03 仍与 `main` 同步，尚未承接 `adr004-v1`**，符合“合入 `main` 后才能同步”的时序，不属本批次缺陷；技术侧未修改协同仓任何文件（协同仓 HEAD `f1fde26`，工作区洁净；`product/` 最近 5 次提交均为产品或基线侧提交）。
- **合入 `main` 后的同步步骤**（以合入提交 `M` 为准）：
  1. 用 `M` 上的生成物全量覆盖第 14 行起的正文，第 1~12 行 wrapper 保留，不得手改正文。
  2. 更新 wrapper 四项字段：镜像来源改为工程仓 `main` 提交 `M`；放行依据改为本次内审与专家评审／负责人确认凭证；契约版本／SSOT 指纹改为 `2026-12-18-adr004-v1`／`4cb23a4403c38b6798ea6d0ef7038527d210309b0508687f5673e67dc94de48f`；原文文件 SHA256 改为 `M` 上生成物的实测值（本分支为 `03a04d8b…744b6`，合入后重算为准）。
  3. 字节比较：RULE-03 第 14 行起与 `git show M:docs/07-contracts/prd-v3-ch6-evidence-contract.md` 逐字节一致（`cmp` 退出码 0），且 `sha256sum` 与 wrapper 所填一致。
  4. 刷新 `STATUS.md`（第 80 行现仍写“`T-0018` 锁定雨云 ROS 保持进行中”）。

### 3.5 产品 PRD 承接范围（技术侧不得修改 `product/`）

协同仓 `product/prd/00-prd-v3.0-master.md` 仍为旧口径：第 795 行“6 段对象存储相对对象键”，`dec005-v2` 引用 9 处，第 923、925 行仍把供应商写为“阿里云 OSS／雨云 ROS”候选；`00-prd-v3.0-master-规则溯源表.md`、`00-prd-v3.0-master-页面清单与交互要点.md`、`product/changelog.md` 同样含旧供应商口径与旧版本号。ADR-004 `:79` 已把这些明确交给产品团队另开受控同步与评审，与现状相符。

## 4. 本次实跑验证与未覆盖声明

- **本次亲自实跑命令与结果**：
  1. `git rev-parse HEAD` → `2d0060f29eca6fdbea093c46e7f3c679caa24209`；`git rev-list --left-right --count origin/main...HEAD` → `0 3`。
  2. `python3 scripts/tech_self_check.py --base origin/main` → 退出码 `0`（4 PASS、1 WARN，摘要见 §1）。
  3. `cd src/backend && PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests/test_evidence_contract.py tests/test_prd_contract_generator.py -p no:cacheprovider -q` → `67 passed in 0.24s`，退出码 `0`。
  4. `src/backend/.venv/bin/python scripts/generate_prd_ch6_contract.py --check` → `生成物与 SSOT 一致`，退出码 `0`。说明：先用系统 `python3` 运行同一命令时因系统解释器缺少 `pydantic` 报 `ModuleNotFoundError`（退出码 1），属本机环境差异；门禁脚本自动选用 `src/backend/.venv` 解释器，其 B6 项结果不受影响。
  5. `src/backend/.venv/bin/ruff check --no-fix --force-exclude` 加 6 个变更 Python 文件 → `All checks passed!`，退出码 `0`（ruff 0.14.13）。
  6. `git diff --check origin/main...HEAD` → 退出码 `2`：仅 `TR-20261218-t0018-adr004-cost.md:3-5` 三行尾随空格（Markdown 双空格换行，源自本 Skill 模板）；代码与生成物无空白问题。
  7. 以 `src/backend/.venv/bin/python` 导入 SSOT：`len(FIELD_DICTIONARY) = 24`，`CONTRACT_VERSION = 2026-12-18-adr004-v1`。
  8. `sha256sum`／`cmp` 比对 RULE-03 正文与 `origin/main`、`HEAD` 生成物（结果见 §3.3、§3.4）。
  9. `jq`／`cat` 读取 `tmp/t0018-ros/high-privilege-result.json` 与 `cost-snapshot.json` 的字段名和取值（对照见 §3.1、TR-P3-01）。
  10. 阅读官方《价格概览》《计费详情》两页（2026-12-19），核对价格、计费规则与容量单位写法。
- **本次未实跑／未覆盖范围**：
  - 未运行 `tests/test_evidence_contract.py`、`tests/test_prd_contract_generator.py` 之外的后端测试，未运行移动端 Vitest、ESLint、类型检查与构建。
  - 未连接真实雨云 ROS 或雨云 API，未执行 `tmp/t0018-ros/high_privilege_probe.py`、`cost_snapshot.py`；对实测结论的采信依据是结果文件与报告的逐项对照，未复现云端过程。
  - 未连接真实 MySQL，未执行 `alembic upgrade`。
  - 未读取 `docs/99-session-handoff/expert/` 及 `.rgignore` 屏蔽的 4 个归档目录；协同仓只读访问限于 `STATUS.md`、`baseline/domain-rules/03-*.md`、`baseline/decisions/` 目录清单、`scripts/README.md` 与 `product/` 四个文件的定点行，未扫描 `reference-materials/` 与 `reviews/*/_archive/`。
  - 未核查飞书任务看板上 T-0018 主卡的当前状态；未核实雨云工单是否已提交及其编号（仓内仅有本地草稿）。
  - 未读取 4 个未跟踪 `.env*` 文件的内容。

## 5. 剩余事项（关单门禁与受控同步）

| 序号 | 事项 | 现状 | 责任与时序 |
| :---: | :--- | :--- | :--- |
| 1 | 雨云官方书面确认（须带工单编号）：3 年／5 年长期支持、Legal Hold 无限期、Object Lock／Versioning／请求附加费用、套餐容量单位 | pending；ADR §3 门禁表只列了第一项（TR-P2-02） | 技术团队提交并回填；**取得带编号回复前 T-0018 主卡不得关闭**，不创建真实长期测试锁 |
| 2 | 桶级应用密钥权限收敛（禁止 Legal Hold OFF 与版本删除的策略口径及实测） | 未列为门禁（TR-P2-01） | 技术团队；建议列为上线门禁，并在 T-0015 存储实现前落实 |
| 3 | TR-P3-01、TR-P3-02 文档修订 | 未处理 | 技术团队；可与后续提交一并处理 |
| 4 | RULE-03 受控同步 | 未同步，当前与 `main@dec005-v2` 字节一致 | 本分支合入 `main` 后按 §3.4 四步执行 |
| 5 | 产品 PRD 承接 | 仍为旧 B304 语义、旧版本号与旧供应商候选口径 | 产品团队另开受控同步与评审；技术侧不修改 `product/` |
| 6 | B304 逻辑路径落库、与 `object_key`／`VersionId`／SHA256 映射及按 B304 导出 | 目标态，未实现 | T-0015 DoD 第 29 条 |
