# `docs/05-verification/internal-reviews/` — 技术团队提审前内部自审报告

本目录用于存放技术团队在**向第三方专家送审或合入 `main` 前**，由 `.agents/skills/tech-self-review/SKILL.md` 产出的五维只读自审报告。

---

## 核心边界与命名规范

1. **命名与只追加纪律**：
   - 报告统一命名为 `TR-YYYYMMDD-<模块或主题>.md`（同日多次复审加 `-2`、`-3`）；
   - 只追加新建报告，严禁修改或删除既有历史自审报告。
2. **与第三方专家评审目录严格隔离**：
   - 本目录属于**技术侧内部自检记录**，**绝不替代** [`../../01-review-reports/`](../../01-review-reports/README.md) 中的第三方专家独立评审与放行裁定；
   - 技术自审不得写入 `docs/01-review-reports/`，也不得读取或写入 `docs/99-session-handoff/expert/`。
3. **只读自审原则**：
   - 执行自审时须先通过 `python3 scripts/tech_self_check.py` 确定性硬门禁，并在报告中如实区分“本次实跑输出”与“未实跑/未覆盖范围”。
