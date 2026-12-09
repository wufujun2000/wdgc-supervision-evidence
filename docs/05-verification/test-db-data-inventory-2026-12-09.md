# 开发测试库首次只读数据盘点报告（2026-12-09）

> **任务归属**：飞书跨团队任务看板 **`T-0012`**  
> **执行日期**：2026-12-09  
> **目标环境**：`dev`（本地隔离 Docker MySQL `127.0.0.1:3307`，数据库 `wdgc_supervision_test`；**未触及任何生产环境或生产 Redis**）  
> **执行方式**：严格只读聚合盘点（`read_only: true`），**未执行任何写入或 `scripts/reset_test_data.py --execute` 清理操作**。  
> **脱敏与隐私合规声明**：本报告仅记录表级计数与前缀/关系链聚合分类，**不含**任何明文凭据、连接串、个人手机号、密码哈希、`openid`/`unionid` 或行级业务明细。

---

## 1. 执行命令与覆盖范围

- **执行命令**（仓库根目录）：
  ```bash
  src/backend/.venv/bin/python scripts/data_inventory.py --env dev --format json
  ```
- **返回状态**：退出码 `0`，`read_only: true`，`missing_tables: []`（脚本定义的 **24 张受盘点表**全部在 `wdgc_supervision_test` 中就绪）。
- **盘点时间点库结构版本**：Alembic 单头 `b4c5d6e7f8a9 (head)`。

---

## 2. 全量聚合盘点结果（24 张受盘点表，合计 634 行）

### 2.1 四分类总览

| 数据分类 | 命中行总数 | 判定依据与构成说明 |
| :--- | :---: | :--- |
| **`system_seed`（系统基线种子）** | **237** | 12 张系统基线表全部匹配 `237 / 237`，**缺失 0 项** |
| **`test_data`（明确测试前缀及衍生链）** | **136** | 由 `E2E` / `ADR` / `R2` 前缀账号与企业（`direct_prefix`）及其关联链（`user_chain`、`tenant_chain`）构成 |
| **`unclassified`（未分类存量数据）** | **261** | 含 `v0.9-test-sa` 测试节点库基线 **216** 行（`1 + 215`）及不带 `E2E`/`ADR`/`R2` 前缀的联调测试数据 **45** 行 |
| **`business_baseline`（显式业务来源标记）** | **0** | 当前表结构不含 `data_origin` 标记列（`schema_has_no_data_origin_column`） |
| **合计（24 表）** | **634** | `237 + 136 + 261 + 0 = 634` |

### 2.2 系统基线种子表（12 张，237 / 237 完整匹配）

| 表名 | 当前总行数 | `system_seed` 匹配 / 预期 | 备注 |
| :--- | :---: | :---: | :--- |
| `sys_dept` | 1 | 1 / 1 | — |
| `sys_dict_type` | 2 | 2 / 2 | — |
| `sys_dict_data` | 5 | 5 / 5 | — |
| `sys_menu` | 191 | 191 / 191 | — |
| `sys_param` | 17 | 17 / 17 | — |
| `sys_role` | 3 | 3 / 3 | — |
| `sys_user` | 42 | 3 / 3 | 另含 `test_data` 30、`unclassified` 9 |
| `sys_user_roles` | 28 | 3 / 3 | 另含 `test_data` 19、`unclassified` 6 |
| `sys_user_wx_binding` | 0 | 0 / 0 | 零行；脚本遵守红线未读取微信标识列 |
| `sys_version` | 10 | 10 / 10 | — |
| `task_cornjob_node` | 1 | 1 / 1 | — |
| `task_storage_node` | 1 | 1 / 1 | — |

### 2.3 业务 / 租户 / 节点库表分布（其余 12 张表）

| 表名 | 当前总行数 | `test_data` | `unclassified` | 判定依据 / 构成备注 |
| :--- | :---: | :---: | :---: | :--- |
| `sys_user`（见上表系统种子外部分） | *(42)* | 30 | 9 | `test_data`：`E2E` 6、`ADR` 24（`direct_prefix`）；`unclassified`：`no_positive_baseline_signal` |
| `sys_user_roles`（见上表系统种子外部分） | *(28)* | 19 | 6 | `test_data`：`user_chain`；`unclassified`：`no_positive_baseline_signal` |
| `plat_enterprise` | 22 | 16 | 6 | `test_data`：`E2E` 6、`ADR` 10（`direct_prefix`）；`unclassified`：`no_positive_baseline_signal` |
| `biz_tenant_member` | 38 | 30 | 8 | `tenant_chain` / `tenant_unclassified` |
| `biz_tenant_owner` | 22 | 16 | 6 | `tenant_chain` / `tenant_unclassified` |
| `biz_tenant_admin` | 6 | 4 | 2 | `tenant_chain` / `tenant_unclassified` |
| `biz_tenant_admin_permission` | 24 | 16 | 8 | `tenant_chain` / `tenant_unclassified` |
| `biz_project` | 2 | 2 | 0 | `ADR` 2（`direct_prefix`） |
| `biz_project_member` | 2 | 2 | 0 | `tenant_chain` |
| `biz_project_member_hazard` | 1 | 1 | 0 | `tenant_chain` |
| `plat_node_baseline_version` | 1 | 0 | 1 | `no_positive_baseline_signal`（对应测试标准节点库 `v0.9-test-sa`） |
| `plat_standard_node` | 215 | 0 | 215 | `version_unclassified`（归属 `v0.9-test-sa` 的 215 条标准节点） |
| `biz_project_baseline_lock` | 0 | 0 | 0 | 零行 |
| `biz_tenant_node_ext` | 0 | 0 | 0 | 零行 |

---

## 3. 覆盖边界与治理提示（供后续重置或扩展参考）

1. **测试节点库未带 `data_origin` 标记**：`plat_node_baseline_version`（1 行，`v0.9-test-sa`）与 `plat_standard_node`（215 行）在盘点中归类为 `unclassified`（计 216 行），另加 45 行未带 `E2E`/`ADR`/`R2` 前缀的联调用户/企业/租户数据，共计 `261` 行 `unclassified`。未来如需对测试库执行清理，须明确区分“保留/重建测试标准节点库”与“清理联调脏数据”，**未经当次明确授权禁止运行 `scripts/reset_test_data.py --execute`**。
2. **脚本覆盖边界（截至 `2a6fb39` 的 24 表）**：当前 `scripts/data_inventory.py` 覆盖至 `2a6fb39` 节点库阶段；后续迁移新增的业务执行表 `biz_project_node`、`biz_project_node_review`（`e1f2a3b4c5d6` / `b4c5d6e7f8a9`）以及 append-only 审计表 `plat_owner_transfer_audit`、`plat_identity_audit` 按当前脚本口径暂未纳入上述 24 张盘点表中。后续如推进测试库全量重置治理，应同步评估将 `biz_project_node` / `biz_project_node_review` 纳入盘点范围。
3. **测试基准确认**：`sys_dept` 等 12 张系统种子表在测试库中 `237 / 237` 零缺失，说明本地隔离测试库基础系统配置处于完整健康状态。
