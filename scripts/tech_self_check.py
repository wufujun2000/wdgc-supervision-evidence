#!/usr/bin/env python3
"""技术团队提审前确定性只读门禁脚本（Code > Prompt）。

串联 5 项 100% 只读校验，任一 FAIL 返回退出码 1，全部通过返回 0：
1. Alembic 单头校验（`alembic heads` 有且仅有 1 个有效 head）
2. B6 契约生成物零漂移校验（`generate_prd_ch6_contract.py --check`）
3. 后端与脚本增量只读 Ruff 检查（`ruff check --no-fix --force-exclude`，规避上游历史债务误报）
4. `vendor/` 零跟踪、零暂存、零本地上游改动校验
5. 敏感文件/构建产物拦截、冻结与专家禁改区拦截、未跟踪敏感文件告警（支持 `--strict-clean`）

用法：
    python3 scripts/tech_self_check.py [--base main] [--strict-clean] [--json] [--allow-expert-paths]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

FORBIDDEN_DIR_SEGMENTS = frozenset({
    "node_modules",
    "dist",
    ".venv",
    ".workbuddy-ai",
    "local-scratch",
})
FORBIDDEN_KEY_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"})
FORBIDDEN_EXACT_NAMES = frozenset({
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "id_dsa",
    "mcp.json",
    ".mcp.json",
    "mcp_config.json",
})
ENV_WHITELIST_PATHS = frozenset({"src/platform-web/.env"})
ENV_TEMPLATE_SUFFIXES = (".example", ".sample", ".template")

ALWAYS_FORBIDDEN_CHANGE_PREFIXES = (
    "docs/02-prd/",
    "docs/06-collaboration/",
    "docs/01-review-reports/_archive/",
    "docs/04-baseline-data/_archive/",
    "docs/99-session-handoff/expert/",
)
EXPERT_ONLY_PREFIX = "docs/01-review-reports/"


@dataclass
class CheckResult:
    """单项检查结构化结果。"""

    name: str
    status: str  # PASS | WARN | FAIL
    summary: str
    details: list[str]

    @property
    def failed(self) -> bool:
        return self.status == "FAIL"


def run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """以只读安全方式执行外部命令，关闭 stdin 避免 PTY 挂起。"""
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


def git_paths_z(repo_root: Path, git_args: list[str]) -> tuple[int, list[str], str]:
    """执行带 -z 的 Git 路径查询，避免非 ASCII 路径被转义。"""
    proc = run_cmd(["git", "-c", "core.quotepath=false", *git_args], cwd=repo_root)
    paths = [item for item in proc.stdout.split("\0") if item]
    return proc.returncode, paths, proc.stderr.strip()


def collect_changed_paths(repo_root: Path, base: str | None) -> tuple[list[str], str | None]:
    """收集待审变更文件相对路径（已排序去重）；若显式 --base 无效则返回错误消息。"""
    seen: set[str] = set()

    for args in (
        ["diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
        ["diff", "--name-only", "--diff-filter=ACMR", "-z"],
        ["ls-files", "--others", "--exclude-standard", "-z"],
    ):
        rc, items, err = git_paths_z(repo_root, args)
        if rc != 0:
            return [], f"git 命令失败 ({' '.join(args)}): {err}"
        seen.update(items)

    if base:
        verify = run_cmd(["git", "rev-parse", "--verify", base], cwd=repo_root)
        if verify.returncode != 0:
            return [], f"指定的 --base 引用不存在: {base}"
        rc, items, err = git_paths_z(
            repo_root,
            ["diff", "--name-only", "--diff-filter=ACMR", "-z", f"{base}...HEAD"],
        )
        if rc != 0:
            return [], f"git diff {base}...HEAD 失败: {err}"
        seen.update(items)
    else:
        branch_proc = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
        main_proc = run_cmd(["git", "rev-parse", "--verify", "main"], cwd=repo_root)
        branch = branch_proc.stdout.strip()
        if branch_proc.returncode == 0 and main_proc.returncode == 0 and branch not in {"main", "HEAD"}:
            rc, items, err = git_paths_z(
                repo_root,
                ["diff", "--name-only", "--diff-filter=ACMR", "-z", "main...HEAD"],
            )
            if rc != 0:
                return [], f"git diff main...HEAD 失败: {err}"
            seen.update(items)

    return sorted(seen), None


def is_sensitive_or_artifact(rel_path: str) -> str | None:
    """若路径命中敏感凭证或禁入仓构建产物，返回命中原因说明，否则返回 None。"""
    path = Path(rel_path)
    name = path.name
    if any(seg in FORBIDDEN_DIR_SEGMENTS for seg in path.parts):
        return "禁入仓目录（依赖/构建产物/本地私有目录）"
    if (
        (name == ".env" or name.startswith(".env."))
        and rel_path not in ENV_WHITELIST_PATHS
        and not name.endswith(ENV_TEMPLATE_SUFFIXES)
    ):
        return "非白名单 .env* 环境配置（仅允许 src/platform-web/.env 与 .env*.example/.sample/.template）"
    if path.suffix.lower() in FORBIDDEN_KEY_SUFFIXES:
        return "私钥或证书文件"
    if name in FORBIDDEN_EXACT_NAMES or name.startswith(("id_rsa.", "id_ed25519.")):
        return "SSH 私钥或 MCP 凭证配置"
    return None


def check_alembic_single_head(repo_root: Path) -> CheckResult:
    """检查 1：Alembic 严格单头校验（不连接数据库）。"""
    backend_dir = repo_root / "src" / "backend"
    if not backend_dir.is_dir():
        return CheckResult("alembic_single_head", "FAIL", "缺少 src/backend 目录", [])

    venv_alembic = backend_dir / ".venv" / "bin" / "alembic"
    if venv_alembic.is_file():
        cmd = [str(venv_alembic), "heads"]
    elif shutil.which("uv"):
        cmd = ["uv", "run", "--no-sync", "alembic", "heads"]
    elif shutil.which("alembic"):
        cmd = ["alembic", "heads"]
    else:
        return CheckResult("alembic_single_head", "FAIL", "未找到 alembic 可执行文件（src/backend/.venv 或 uv）", [])

    proc = run_cmd(cmd, cwd=backend_dir)
    if proc.returncode != 0:
        err_lines = [line for line in (proc.stderr or proc.stdout).splitlines() if line.strip()]
        return CheckResult("alembic_single_head", "FAIL", f"alembic heads 执行失败 (rc={proc.returncode})", err_lines[:10])

    head_lines = [
        line.strip()
        for line in proc.stdout.splitlines()
        if line.strip()
        and "(head)" in line
        and not line.strip().startswith(("INFO", "WARNING", "DEBUG", "ERROR"))
        and re.match(r"^[0-9A-Za-z_-]+\b", line.strip())
    ]
    if len(head_lines) != 1:
        return CheckResult(
            "alembic_single_head",
            "FAIL",
            f"期望恰好 1 个 Alembic head，实际发现 {len(head_lines)} 个",
            head_lines or proc.stdout.splitlines()[:10],
        )
    return CheckResult("alembic_single_head", "PASS", f"单头正常: {head_lines[0]}", [])


def check_b6_contract(repo_root: Path) -> CheckResult:
    """检查 2：B6 契约生成物与 evidence_contract SSOT 零漂移校验。"""
    generator = repo_root / "scripts" / "generate_prd_ch6_contract.py"
    if not generator.is_file():
        return CheckResult("b6_contract_check", "FAIL", "缺少 scripts/generate_prd_ch6_contract.py", [])

    venv_python = repo_root / "src" / "backend" / ".venv" / "bin" / "python"
    py_bin = str(venv_python) if venv_python.is_file() else sys.executable
    proc = run_cmd([py_bin, str(generator), "--check"], cwd=repo_root)
    output_lines = [line.strip() for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.strip()]
    if proc.returncode != 0:
        return CheckResult("b6_contract_check", "FAIL", f"B6 契约校验失败 (rc={proc.returncode})", output_lines[:10])
    summary = output_lines[0] if output_lines else "B6 契约零漂移"
    return CheckResult("b6_contract_check", "PASS", summary, [])


def check_ruff_incremental(repo_root: Path, changed_paths: list[str], base_err: str | None) -> CheckResult:
    """检查 3：后端与脚本增量只读 Ruff 检查（禁用自动修复）。"""
    if base_err:
        return CheckResult("ruff_readonly_incremental", "FAIL", base_err, [])

    backend_dir = repo_root / "src" / "backend"
    targets = [
        rel
        for rel in changed_paths
        if (rel.startswith("src/backend/") or rel.startswith("scripts/"))
        and rel.endswith((".py", ".pyw"))
        and (repo_root / rel).is_file()
    ]
    mode = f"增量检查 {len(targets)} 个变更 Python 文件"
    if not targets:
        fallback = [rel for rel in ("src/backend/evidence_contract", "scripts/tech_self_check.py") if (repo_root / rel).exists()]
        if not fallback:
            return CheckResult("ruff_readonly_incremental", "PASS", "无变更 Python 文件且回退目标不存在，跳过", [])
        targets = fallback
        mode = f"无变更 Python 文件，回退校验 {', '.join(targets)}"

    venv_ruff = backend_dir / ".venv" / "bin" / "ruff"
    abs_targets = [str(repo_root / rel) for rel in targets]
    if venv_ruff.is_file():
        cmd = [str(venv_ruff), "check", "--no-fix", "--force-exclude", *abs_targets]
    elif shutil.which("uv"):
        cmd = ["uv", "run", "--no-sync", "ruff", "check", "--no-fix", "--force-exclude", *abs_targets]
    elif shutil.which("ruff"):
        cmd = ["ruff", "check", "--no-fix", "--force-exclude", *abs_targets]
    else:
        return CheckResult("ruff_readonly_incremental", "FAIL", "未找到 ruff 可执行文件（src/backend/.venv 或 uv）", [])

    proc = run_cmd(cmd, cwd=backend_dir)
    if proc.returncode != 0:
        lines = [line for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.strip()]
        return CheckResult("ruff_readonly_incremental", "FAIL", f"Ruff 静态检查未通过（{mode}）", lines[:30])
    return CheckResult("ruff_readonly_incremental", "PASS", f"All checks passed!（{mode}）", [])


def check_vendor_zero_touch(repo_root: Path) -> CheckResult:
    """检查 4：`vendor/` 零 Git 跟踪、零暂存、零本地上游改动。"""
    findings: list[str] = []

    for label, args in (
        ("已跟踪 vendor/ 文件", ["ls-files", "-z", "vendor"]),
        ("工作区修改 vendor/", ["diff", "--name-only", "-z", "--", "vendor"]),
        ("暂存区改动 vendor/", ["diff", "--cached", "--name-only", "-z", "--", "vendor"]),
    ):
        rc, items, err = git_paths_z(repo_root, args)
        if rc != 0:
            findings.append(f"{label}检查失败: {err}")
        elif items:
            findings.extend(f"{label}: {p}" for p in items[:10])

    vendor_dir = repo_root / "vendor"
    nested_checked = 0
    if vendor_dir.is_dir():
        candidates = [vendor_dir, *[p for p in sorted(vendor_dir.iterdir()) if p.is_dir()]]
        for repo in candidates:
            if (repo / ".git").exists():
                nested_checked += 1
                proc = run_cmd(["git", "-c", "core.quotepath=false", "status", "--porcelain"], cwd=repo)
                if proc.returncode != 0:
                    findings.append(f"嵌套仓状态检查失败 ({repo.relative_to(repo_root)}): {proc.stderr.strip()}")
                elif proc.stdout.strip():
                    for line in proc.stdout.splitlines()[:10]:
                        findings.append(f"嵌套仓存在改动 ({repo.relative_to(repo_root)}): {line}")

    if findings:
        return CheckResult("vendor_zero_touch", "FAIL", f"检测到 {len(findings)} 处 vendor/ 违规或脏状态", findings)

    detail = f"已核验 {nested_checked} 个本地嵌套仓洁净" if nested_checked else "本地无 vendor/ 嵌套仓，Git 跟踪洁净"
    return CheckResult("vendor_zero_touch", "PASS", detail, [])


def check_sensitive_and_cleanliness(
    repo_root: Path,
    changed_paths: list[str],
    base_err: str | None,
    *,
    strict_clean: bool,
    allow_expert_paths: bool,
) -> CheckResult:
    """检查 5：敏感文件/构建产物、冻结与专家禁改区及工作区洁净度校验。"""
    if base_err:
        return CheckResult("sensitive_forbidden_and_cleanliness", "FAIL", base_err, [])

    failures: list[str] = []
    warnings: list[str] = []

    for label, args in (
        ("已跟踪敏感/禁入仓文件", ["ls-files", "-z"]),
        ("已暂存敏感/禁入仓文件", ["diff", "--cached", "--name-only", "-z"]),
    ):
        rc, items, err = git_paths_z(repo_root, args)
        if rc != 0:
            failures.append(f"{label}扫描失败: {err}")
            continue
        for rel in items:
            reason = is_sensitive_or_artifact(rel)
            if reason:
                failures.append(f"{label} [{reason}]: {rel}")

    forbidden_prefixes = list(ALWAYS_FORBIDDEN_CHANGE_PREFIXES)
    if not allow_expert_paths:
        forbidden_prefixes.append(EXPERT_ONLY_PREFIX)

    for rel in changed_paths:
        for prefix in forbidden_prefixes:
            if rel.startswith(prefix):
                failures.append(f"禁止修改冻结/专家独占区 ({prefix}): {rel}")
                break

    rc_untracked, untracked, err_untracked = git_paths_z(repo_root, ["ls-files", "--others", "--exclude-standard", "-z"])
    if rc_untracked != 0:
        failures.append(f"未跟踪文件扫描失败: {err_untracked}")
    else:
        for rel in untracked:
            reason = is_sensitive_or_artifact(rel)
            if reason:
                warnings.append(f"工作区未跟踪文件切勿 git add [{reason}]: {rel}")

    if strict_clean:
        status_proc = run_cmd(["git", "-c", "core.quotepath=false", "status", "--porcelain"], cwd=repo_root)
        if status_proc.returncode != 0:
            failures.append(f"git status --porcelain 执行失败: {status_proc.stderr.strip()}")
        elif status_proc.stdout.strip():
            dirty_lines = [line for line in status_proc.stdout.splitlines() if line.strip()]
            failures.append(f"--strict-clean 失败：工作区存在 {len(dirty_lines)} 项未提交/未跟踪改动")
            failures.extend(dirty_lines[:10])

    if failures:
        return CheckResult(
            "sensitive_forbidden_and_cleanliness",
            "FAIL",
            f"发现 {len(failures)} 项敏感/禁改区或洁净度阻断项",
            failures + warnings,
        )
    if warnings:
        return CheckResult(
            "sensitive_forbidden_and_cleanliness",
            "WARN",
            f"无阻断项，但有 {len(warnings)} 项未跟踪本地敏感文件提醒（切勿 git add）",
            warnings,
        )
    return CheckResult("sensitive_forbidden_and_cleanliness", "PASS", "敏感文件、禁改区与工作区洁净度校验通过", [])


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="技术团队提审前确定性只读门禁脚本（5 项校验）")
    parser.add_argument("--base", help="对比基线分支或 commit（例如 main）；未传时检查工作区，若在非 main 分支则同时包含 main...HEAD")
    parser.add_argument("--strict-clean", action="store_true", help="要求 git 工作区完全干净（任何未提交或未跟踪文件均判定 FAIL）")
    parser.add_argument("--allow-expert-paths", action="store_true", help="仅专家侧复核时放行 docs/01-review-reports/ 变更检查（技术侧禁止启用）")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结构化结果")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo_root = Path(__file__).resolve().parent.parent
    changed_paths, base_err = collect_changed_paths(repo_root, args.base)

    results = [
        check_alembic_single_head(repo_root),
        check_b6_contract(repo_root),
        check_ruff_incremental(repo_root, changed_paths, base_err),
        check_vendor_zero_touch(repo_root),
        check_sensitive_and_cleanliness(
            repo_root,
            changed_paths,
            base_err,
            strict_clean=args.strict_clean,
            allow_expert_paths=args.allow_expert_paths,
        ),
    ]
    exit_code = 1 if any(item.failed for item in results) else 0

    if args.json:
        payload = {
            "repo_root": str(repo_root),
            "base": args.base,
            "exit_code": exit_code,
            "checks": [asdict(item) for item in results],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"[tech_self_check] repo={repo_root} base={args.base or 'auto'} changed={len(changed_paths)}")
        for item in results:
            print(f"  [{item.status}] {item.name}: {item.summary}")
            for detail in item.details:
                print(f"      - {detail}")
        print(f"[tech_self_check] result={'PASS' if exit_code == 0 else 'FAIL'} (exit={exit_code})")

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
