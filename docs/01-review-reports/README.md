# `docs/01-review-reports/` — 第三方专家独立评审与复验报告

> **定位说明（2026-12-05 经项目负责人与专家沟通确认）**  
> 本目录承载**工程代码仓侧**的独立评审与复验报告，涵盖**代码、安全、数据库迁移、工程架构及分支合入把关**（统一命名 `E-review-<主题>-YYYY-MM-DD.md`）。  
> **PRD、交互原型与业务口径评审**统一在协同仓 `wdgc-supervision-evidence-collab` 的 `reviews/<模块>/r*-expert.md` 开展；若专家在工程仓代码/安全/架构评审中发现**涉及业务口径或需产品调整 PRD/原型**的问题，须在协同仓对应模块追加一份**无需打开工程仓也能独立读懂的 `r*-expert.md`**（长期生效口径经项目负责人确认后沉淀至 `baseline/`）。

---

## 一、现行有效报告（工程仓把关结论）

| 报告文件 | 日期 | 评审主题 |
| :--- | :---: | :--- |
| [`E-review-B0-ADR001-2026-11-25.md`](./E-review-B0-ADR001-2026-11-25.md) | 2026-11-25 | B0 多租户身份底座与 `ADR-001` 独立评审 |
| [`E-review-B0-C1C3-recheck-2026-11-27.md`](./E-review-B0-C1C3-recheck-2026-11-27.md) | 2026-11-27 | B0 C1～C3 修复项快速复验 |
| [`E-review-D1-B1B6-T01T08-2026-12-02.md`](./E-review-D1-B1B6-T01T08-2026-12-02.md) | 2026-12-02 | D1 新契约、B1/B6 生成器与 T01～T08 评审 |
| [`E-review-D1-B1B6-T01T08-recheck-2026-12-02.md`](./E-review-D1-B1B6-T01T08-recheck-2026-12-02.md) | 2026-12-02 | D1/B1/B6 与 T01～T08 修复复验 |
| [`E-review-dual-env-db-isolation-2026-12-02.md`](./E-review-dual-env-db-isolation-2026-12-02.md) | 2026-12-02 | 双环境配置与数据库隔离专项评审 |
| [`E-review-dual-env-db-isolation-recheck-2026-12-02.md`](./E-review-dual-env-db-isolation-recheck-2026-12-02.md) | 2026-12-02 | 双环境数据库隔离修复复验 |
| [`E-review-baseline-hardening-and-dec005-prep-2026-12-03.md`](./E-review-baseline-hardening-and-dec005-prep-2026-12-03.md) | 2026-12-03 | 一期底座安全加固与 `DEC-005` 结构就绪预备评审 |
| [`E-review-hardening-and-dec005-prep-recheck-2026-12-04.md`](./E-review-hardening-and-dec005-prep-recheck-2026-12-04.md) | 2026-12-04 | 一期底座安全加固与 `DEC-005` 阶段二独立复核（`Approve with Minor Comments`） |

---

## 二、历史归档 `_archive/`（PRD v1.0～v2.5 时期，已作废）

以下 10 份历史文件属于 **PRD v1.0～v2.5 时期**（含旧 347 节点 / 12 类、v2.5 歧义清单等已作废口径），已随 [`docs/02-prd/`](../02-prd/README.md) 一并作废。**2026-12-05 由技术团队按专家建议统一通过 `git mv` 归档至 `_archive/`，报告原文内容未作改动**；所有 AI Agent 在日常开发与评审中**默认禁止读取**，并已加入仓库根目录 [`.rgignore`](../../.rgignore) 屏蔽检索：

1. `document-feasibility-review-2026-11-12.md`
2. `prd-v2.1-follow-up-review-2026-11-14.md`
3. `prd-v2.2-follow-up-review-2026-11-15.md`
4. `prd-v2.3-business-poc-checklists-review-2026-11-15.md`
5. `prd-v2.3-ci-v1.5-follow-up-review-2026-11-15.md`
6. `prd-v2.3-github-follow-up-review-2026-11-15.md`
7. `prd-v2.3-v1.4-follow-up-review-2026-11-15.md`
8. `response-to-business-objections-2026-11-17.md`
9. `response-to-round2-objections-2026-11-17.md`
10. `third-party-review-2026-11-19-50-ambiguity-and-v2.5.md`

---

## 三、旧路径映射说明

`docs/02-prd/`、`docs/06-collaboration/`、`docs/temp/` 以及上述归档报告正文中出现的 `docs/01-review-reports/<旧文件名>`，均为冻结或归档前的历史路径，现对应 `docs/01-review-reports/_archive/<同名文件>`。已冻结目录及归档原文按仓库规则不作回改，溯源时请按此映射查阅。

---

## 四、维护约定

- 新增工程仓评审与复验报告由**第三方专家评审侧**写在本目录根层（`E-review-<主题>-YYYY-MM-DD.md`）；
- 后续任何报告归档、移动或规则变更须经**项目负责人明确授权**。
