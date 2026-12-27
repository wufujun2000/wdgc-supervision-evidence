# `T-0036` B3-B 合规出证、法定台账导出、归档销毁与双端前置 3 接口返修复验报告

| 项目 | 内容 |
| :--- | :--- |
| 关联任务 | 飞书跨团队任务看板 **`T-0036`**（`P0-阻塞主线`，`record_id: reczz28qBR6ocZAW`，拆自未关闭预备卡 `T-0015`） |
| 复验对象 | 工程仓分支 **`origin/feat/t0036-b3b-compliance-and-pre-fe-apis`**（返修 HEAD **`19d2e8ba88c43e82bea1827b68f19dfe5e9fad07`** / `19d2e8b`，相对首轮已审提交 `fbb034f` 增量 2 提交：`9ccdbc9` 修复代码与测试 → `19d2e8b` 三轮内审落盘，共 `5` 个文件、`+400 / -53` 行；`git merge-base --is-ancestor fbb034f 19d2e8b` 确认未重写历史；对比 `origin/main@1caf4ae`，`git merge-tree --write-tree` 零冲突 `d8663fbe9c9415e546c44c2488c9bbb3ee21bdce`） |
| 复验依据 | ① 首轮独立复核报告 [`E-review-t0036-b3b-compliance-and-pre-fe-apis-2026-12-26.md`](./E-review-t0036-b3b-compliance-and-pre-fe-apis-2026-12-26.md)（工程仓 `main@1caf4ae`）；<br>② 技术团队第三轮独立自审 `docs/05-verification/internal-reviews/TR-20261226-t0036-b3b-compliance-and-pre-fe-apis-3.md`（`Ready for Expert Review`，0 P0 / 0 P1 / 0 P2）；<br>③ 协同仓权威基线（`origin/main@f9c6691`）：`DEC-003`、`DEC-004`、`DEC-005`（含 §六 `@ c909fe3`）、`RULE-01 v1.2`、`RULE-03`（`2026-12-18-adr004-v1`）、`RULE-04`、`handoff/00-prd-v3.0-master-text-v1.1 @ 3ce2779`；<br>④ 飞书看板 `T-0028` DoD #7（2026-12-23 负责人拍板防倒填取较晚值兜底公式）；<br>⑤ **2026-12-27 项目负责人书面拍板口径（`Approve with Minor Comments` 放行，且 `T-0036-E-P2-02` 显式裁定「一期已评估放弃 / Won't Fix，不再挂卡跟进」）**。 |
| 复验方式与透明边界 | 全程严格只读，未修改任何业务代码、迁移脚本、测试代码、前端代码或协同仓文件：<br>1. 逐行审查 `fbb034f..19d2e8b` 全部 5 个增量变更文件（3 个 `compliance/` 源码文件、1 个测试文件、1 份内审报告）；<br>2. 在本机执行独立 Git 祖先链与 `merge-tree` 校验、全分支 34 文件禁改区扫描、4 个增量 Python 文件 AST 语法与高权/调试残留扫描、B6 契约 ↔ `RULE-03` 逐字节 SHA256 比对、20 份 Alembic 迁移单头校验；<br>3. 如实标注环境边界：本机无 `src/backend/.venv`、无运行中 MySQL 8.0 / Redis / 雨云 ROS 凭据，未在本地独立复跑 `tech_self_check.py`、`ruff`、`pytest`、MySQL 8.0 迁移往返及真实 ROS S3 联调（详见第三节）。 |
| **最终裁定** | **`Approve with Minor Comments`（放行合入 `main`）—— 0 Blocker / 0 P1 / 1 Low（已显式 Won't Fix）**<br>首轮 `T-0036-E-P0-01` 与 `T-0036-E-P2-01` 均 **CLOSED**；唯一遗留低优项 **`T-0036-E-P2-02`**（未传 `duty_tag` 时的 SQL 分页扩展性优化）已由项目负责人 **2026-12-27** 显式裁定为 **「① 一期已评估放弃（Won't Fix），不再挂卡跟进」**，Zero-Drop 关单门禁已闭环清零。 |

---

## 一、双层总评（先通俗、后精准口径）

- **【通俗说明（给人看）】**：技术团队本次返修非常干净利落，首轮指出的防倒填安全漏洞和 3 处下载防护小建议已全部补齐并通过三轮内部自审：
  1. **防倒填竣工日期漏洞已彻底堵死**：现在算 3 年/5 年到期时间时，系统会自动拿「手填实际竣工日期」和「项目最后一条已存证照片时间（含该照片自身存证时间）」取较晚的那个再起算；即便恶意把竣工日期倒填成 4 年前或 `2020-01-01`，当日刚存证的照片也会牢牢锁在保护期内、销毁请求直接拦截报错，同时不影响正常项目晚几天补录单据；
  2. **下载安全小收口全部落地**：归档包和审批单下载报错统一带上“禁止浏览器缓存”标记；归档包缺少完整性摘要时默认拒下载（大文件算哈希移至后台线程防卡顿）；单件下载碰到数据库提交失败自动清理临时文件防残留；
  3. **低优分页优化已按负责人拍板核销**：未传履职标签时的内存分页优化（`E-P2-02`）已由项目负责人明确裁定一期评估放弃（不再挂卡跟进）。本次零表结构改动、零契约改动、与主分支合入零冲突，**正式放行合入 `main`**。
- **【精准口径与锚点（给 Agent / 开发看）】**：复验对象 `origin/feat/t0036-b3b-compliance-and-pre-fe-apis@19d2e8b`（相对 `fbb034f` 增量 `9ccdbc9` + `19d2e8b`，未重写历史；`merge-tree` 对比 `origin/main@1caf4ae` 零冲突）。首轮 `T-0036-E-P0-01`（Blocker）与 `T-0036-E-P2-01`（Low，3 子项）均已源码核验与对抗单测实证 **CLOSED**，零新增问题；`T-0036-E-P2-02`（Low）经 2026-12-27 项目负责人显式裁定 **Won't Fix（一期已评估放弃，不再挂卡跟进）**，满足 Zero-Drop 关单门禁。正式裁定 **`Approve with Minor Comments`**，放行合入 `main`（保留 `19d2e8b` 为合并提交第二父 `--no-ff`）。

---

## 二、首轮问题逐项闭环核验表

| 编号 | 级别与首轮要求 | 增量代码与单测实证（`fbb034f..19d2e8b`） | 复验结论 |
| :---: | :--- | :--- | :---: |
| **`T-0036-E-P0-01`** | **Blocker / P0**（必清零：落实 `max(actual_completion_date, 项目最后一条已固化证据 B302 日期) + 3/5年` 防倒填兜底与对抗单测） | 1. `compliance/helpers.py:204-209,264-277,328-346`：新增 `attested_to_cn_date()`（兼容 SQLite naive 读回并统一转东八区日期）；`evaluate_media_retention` 新增 `project_last_attested_date`，按 `base_date = max(completion_date, project_last_attested_date, media_attested_cn_date)` 计算 `retain_until = add_years_safe(base_date, retention_years)`，并在触发倒填保护时输出明确「按竣工日期与项目末次存证日期取较晚值起算」提示；<br>2. `compliance/service.py:240-254,388-396,454-462,933-942,1022-1028`：新增 `_load_project_last_attested_date()`（按 `tenant_id + project_id` 聚合 `status in ("sealed", "disposed")` 且未软删的最新 `attested_at`，不受 `SP`/`SA` 分类裁剪干扰），并在 `search_evidence`、`trace_evidence`、`list_retention_status`、`execute_controlled_disposal` 全路径透传（`excel_builder.py:443` 仅消费 `retention_class`，零不一致）；<br>3. `test_t0036_b3b_compliance_and_pre_fe.py:892-1019,1140-1178`：已覆盖「当日固化＋倒填 4 年前/`2020-01-01` → `retained_locked`、`disposable=False`、`409 EX-16`」及「竣工改 6 年前但末次存证仍在 4 年前 → 03 验收 P 类仍拦 `409 EX-16`」多场景对抗，且同步回拨 `attested_at` 后正例受控销毁 `201` 仍通。 | **CLOSED** |
| **`T-0036-E-P2-01`** | **Low / P2**（建议返修顺手收口：下载异常 `no-store`、`package_sha256` 空值 fail-closed、单件下载提交异常清临时文件） | 1. `compliance/controller.py:35-43,196-200,285-291`：新增 `_no_store_error(exc)` 同时保护归档 ZIP 下载与销毁审批单附件下载；<br>2. `compliance/service.py:73-81,722-736`：`prepare_archive_job_download` 缺 `package_sha256` 直接 fail-closed 返 `409 EX-15`，并将大文件哈希计算移至 `asyncio.to_thread(_compute_file_sha256, pkg)`；<br>3. `compliance/service.py:882-907`：`prepare_single_media_download` 包裹 DB 更新/审计/`commit()`，异常自动 `tmp_path.unlink(missing_ok=True)`；<br>4. `test_t0036_b3b_compliance_and_pre_fe.py:1206-1296`：三项均有直接回归覆盖（篡改归档与空 `package_sha256=""` 均返 `409 EX-15` + `no-store`；模拟 `db.commit()` 抛 `RuntimeError` 后临时目录零残留）。 | **CLOSED** |
| **`T-0036-E-P2-02`** | **Low / P2**（未传 `duty_tag` 时的内存分页扩展性优化；2026-12-26 已拍板不强求本次改动） | 维持既有 `search_evidence` 实现，未扩大返修范围。**【2026-12-27 项目负责人显式裁定】① 一期已评估放弃（Won't Fix），不再挂卡跟进。** | **Won't Fix（Zero-Drop 清零）** |

---

## 三、本次复验亲自实证项与未覆盖边界

| 验证项 | 验证主体与方式 | 结果与客观边界 |
| :--- | :--- | :--- |
| **增量历史完整性与合入冲突检查** | **专家亲自执行（Git）** | `git merge-base --is-ancestor fbb034f 19d2e8b` 返回 `ANCESTOR_OK`（未重写历史）；`git merge-tree --write-tree origin/main 19d2e8b` 零冲突（树对象 `d8663fbe9c9415e546c44c2488c9bbb3ee21bdce`）。 |
| **全分支 34 文件禁改区扫描** | **专家亲自执行（Git）** | `FORBIDDEN_PATHS = []`（`vendor/`、`evidence_contract/`、`docs/07-contracts/`、双端前端与 `.env*` 零触碰）。 |
| **增量 4 Python 文件 AST 与禁调/残留扫描** | **专家亲自执行（Python）** | `AST_ERRS = []`，`delete_object`/`delete_objects`/`put_object_legal_hold`/`put_object_retention`/`BypassGovernanceRetention`/`breakpoint`/`TODO`/`FIXME` 全部 `TOK_HITS = []`。 |
| **B6 契约与协同仓 `RULE-03` 逐字节校验** | **专家亲自执行（SHA256）** | 双方正文 SHA256 均为 `03a04d8b629860fe4b210b6fa6be80d928c9a55f874dded389249125ab6744b6`（`match=True`）。 |
| **Alembic 单头校验** | **专家亲自执行（Python AST）** | 全仓 20 个迁移保持唯一单头 **`b0c1d2e3f4a5`**（本次返修零迁移、零表结构变更）。 |
| **`tech_self_check.py` / `ruff` / `pytest` / MySQL 8.0** | **受本机环境限制未复跑（技术侧自报）** | 本机无 `src/backend/.venv`、无运行中 MySQL 8.0 / Redis / 雨云 ROS 凭据，未在本地复跑 `tech_self_check.py`、`ruff`、9 组 SQLite `pytest`（技术侧自报 `152 passed / 0 failed`）、真实 MySQL 8.0 迁移与并发回归及真实 ROS S3 流式下载/打包。 |
| **外部上线门禁边界** | **诚实边界声明** | 生产级独立对象锁服务与上传凭证权限隔离仍归属 **`T-0028`**（上线前强制门禁），本卡不构成生产防删权限闭环。 |

---

## 四、合入与关单前动作指引

1. **受控合入 `main`**：请技术团队将 **`origin/feat/t0036-b3b-compliance-and-pre-fe-apis @ 19d2e8b`** 以 **`--no-ff`** 合入工程仓 `main`，**保留 `19d2e8b` 为合并提交第二父**。
2. **合入后回归**：合入完成后在 `main` 补跑 `python3 scripts/tech_self_check.py --base origin/main` 与核心专项回归，确认全绿。
3. **刷新协同仓状态看板**：在协同仓 `STATUS.md` 登记工程仓新 `main` 水位、Alembic 单头 **`b0c1d2e3f4a5`** 及「一期业务后端 API 100% 收口」里程碑。
4. **回填双仓 Commit 并转回关单**：将工程仓合并提交与协同仓 `STATUS.md` 刷新提交哈希回填至飞书看板 **`T-0036`**，将状态置为 **`待确认关闭`** 并转回 **`项目负责人`** 确认关单。
5. **Zero-Drop 关单门禁说明**：本报告唯一低优项 **`T-0036-E-P2-02`** 已由项目负责人于 **2026-12-27** 显式裁定为 **「① 一期已评估放弃（Won't Fix），不再挂卡跟进」**，关单时可直接核销归档，无需再并入未关闭卡或新建预备卡。
6. **红线声明**：本报告仅写入工程仓专家白名单路径（`docs/01-review-reports/`），未修改任何业务/迁移/测试/脚本/前端代码，未触碰 `vendor/`、历史冻结目录、`docs/99-session-handoff/tech/` 或协同仓文件。
