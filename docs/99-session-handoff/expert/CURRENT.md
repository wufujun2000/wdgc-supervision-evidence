# 第三方专家评审会话交接指针（CURRENT）

> **维护归属**：仅限**第三方专家评审团队 Agent** 覆写更新（技术侧严禁修改）｜**定位**：非权威导读指针（唯一真值认协同仓 `baseline/`、`STATUS.md` 与工程仓 `docs/01-review-reports/`）。  
> **最后更新**：2026-12-04（工程仓 `main` 基于 `070ffb0` 落盘 `97dcafc` 独立复核放行报告 ／ 协同仓 `main` `fe2e621`＋看板更新，含第一段冻结标签 `handoff/01-tenant-identity-auth-v1.0` `@ f0b2983`）

---

## 1. 当前双仓水位与评审水线

- **工程仓 `main`**：`070ffb0`（及紧随本次复核放行报告提交）
  - **已复核放行分支**：`origin/feat/hardening-and-dec005-prep`（`97dcafc`）已通过第三方独立代码与契约复核 **`Approve with Minor Comments`**（0 阻塞 / 7 项非阻塞随行建议），正式放行合并工程仓 `main`；详见 [`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](../01-review-reports/E-review-hardening-and-dec005-prep-recheck-2026-12-04.md)。
- **协同仓 `main`**：`fe2e621`（及紧随本次 `STATUS.md` 同步更新）
  - **第一段冻结与三棒更名收口**：第一段已三方闭环并打标 `handoff/01-tenant-identity-auth-v1.0`（`@ f0b2983`）；整本 PRD 已更名为 [`00-prd-v3.0-master.md`](../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)（新评审目录 `reviews/00-prd-v3.0-master/`），[`RULE-01`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) 已升级至 `v1.2`。
  - **最高准绳与第二段**：产品按 [`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) 推进第二段与双端原型（第 6 章待合并 `main` 后覆盖新版 `RULE-03` 解锁）。

## 2. 下一会话必读入口（5 个）

1. 双仓规则：[`工程仓 AGENTS.md`](../../AGENTS.md) ＋ [`协同仓 AGENTS.md`](../../../wdgc-supervision-evidence-collab/AGENTS.md)（严禁主动扫描 `reference-materials/` 二进制原件、`_archive/`、`docs/06-collaboration/` 与 `docs/99-session-handoff/tech/`）
2. **最新最高口径与主需求**：[`DEC-005`](../../../wdgc-supervision-evidence-collab/baseline/decisions/DEC-005-一期履职留痕业务边界与口径总定调.md) ＋ [`RULE-01 v1.2`](../../../wdgc-supervision-evidence-collab/baseline/domain-rules/01-租户身份与权限体系口径.md) ＋ [`00-prd-v3.0-master.md`](../../../wdgc-supervision-evidence-collab/product/prd/00-prd-v3.0-master.md)
3. 协同仓看板与历史基线：[`STATUS.md`](../../../wdgc-supervision-evidence-collab/STATUS.md)、`DEC-001`~`DEC-004`、`RULE-02`~`RULE-04`
4. **最新复核放行报告与专项单**：[`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](../01-review-reports/E-review-hardening-and-dec005-prep-recheck-2026-12-04.md) ＋ [`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](../01-review-reports/E-review-baseline-hardening-and-dec005-prep-2026-12-03.md)
5. 第二段新评审入口：`reviews/00-prd-v3.0-master/`（第一段已冻结归档至 `_archive/`）

## 3. 当前高优未闭环待办（3 条主线）

1. **合入 `main` 后立即覆盖协同仓新版 `RULE-03`**：待技术团队将 `feat/hardening-and-dec005-prep`（`97dcafc`）合并至工程仓 `main` 后，逐字节镜像覆盖协同仓 `RULE-03`（`2026-12-03-dec005-v2`，SSOT 指纹 `69987cc97888352a1bac8737b9b2b610ecc83f5c4ecc2ae30b3679b1d574698b`）并二次刷新 `STATUS.md` 解锁产品第 6 章。
2. **跟进产品第二段正文与双端原型首轮评审（`reviews/00-prd-v3.0-master/`）**：把关 `5.4~5.7`、`7.4`、第 8 章与 `9.2` 及双端原型（`min_duty_role` 向下兼容、禁相册实拍与 D-04 参数）。
3. **B2/B3 复核追踪**：复验本次 7 项非阻塞建议（`lock_version` 乐观锁、`unfreeze` Owner 校验、`B304` 细粒度校验等）及真机 MySQL 8.0 / 微信物理真机 PoC 补测。

## 4. 本机 / 运行环境注意事项

- 评审前须先对双仓执行 `git pull --rebase`（工程仓工作区保留未跟踪 `.workbuddy-ai/`，提交时严禁 `git add .` 混入该目录）。
- 本机无 Docker 且默认无 `src/backend/.venv`：可在 `tmp/` 隔离构建只读测试 venv（Intel macOS 无 Rust 须用预编译 wheel 跑通后即删 `tmp/` 缓存），需 MySQL 8.0 / Redis / 真机微信的环境标注验证边界。
- 严禁触碰 `product/`、他人回复正文、工程仓业务实现代码及禁读目录；评审坚持“抓大放小、实证精准、三层跨检”。