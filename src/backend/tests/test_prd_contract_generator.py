"""B6 契约生成器同源校验：生成物 ↔ SSOT 零漂移、确定性、可嵌入锚点（DEC-001 铁律 6）。

任何字典/字段/命名/留存变更若未重跑生成器，本测试立即失败（等同 `--check`）。
"""

import importlib.util
import re
import sys
from dataclasses import replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
GENERATOR_PATH = REPO_ROOT / "scripts" / "generate_prd_ch6_contract.py"
ARTIFACT_PATH = REPO_ROOT / "docs" / "07-contracts" / "prd-v3-ch6-evidence-contract.md"

sys.path.insert(0, str(REPO_ROOT / "src" / "backend"))


def _load_generator():
    spec = importlib.util.spec_from_file_location("prd_ch6_contract_generator", GENERATOR_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATOR = _load_generator()


def test_render_deterministic() -> None:
    """同一 SSOT 重复渲染输出完全一致（生成物可信、可 diff 审查）。"""
    assert GENERATOR.render() == GENERATOR.render()


def test_committed_artifact_zero_diff() -> None:
    """仓库内生成物必须与 SSOT 实时渲染零 diff（防字典/生成物漂移的核心闸）。"""
    assert ARTIFACT_PATH.exists(), "生成物缺失，请先运行 scripts/generate_prd_ch6_contract.py"
    assert ARTIFACT_PATH.read_text(encoding="utf-8") == GENERATOR.render()


def test_artifact_fingerprint_and_anchors() -> None:
    content = ARTIFACT_PATH.read_text(encoding="utf-8")
    assert GENERATOR.contract_fingerprint() in content  # SSOT 指纹嵌入
    for anchor in (
        "禁止手改",
        "A-册-E序",
        "T-00",
        "00_非清单影像",
        "99_竣工归档总索引",
        "选项 B",
        "B304",
        "对象级",
        "biz_project_baseline_lock",
        "min_duty_role",
        "SYSADMIN",
    ):
        assert anchor in content, f"生成物缺少锚点: {anchor}"
    assert "MONITOR_RAW" not in content


def test_payload_includes_retention_actuals_and_regex_ssot() -> None:
    """指纹载荷必须含四档留存实算结果与节点/扩展/T-00 正则源码。"""
    from evidence_contract import (
        ANY_NODE_CODE_PATTERN,
        DOC_NO_PATTERN,
        EXT_NODE_CODE_PATTERN,
        NODE_CODE_PATTERN,
        PROJECT_CODE_PATTERN,
        RetentionClass,
    )

    payload = GENERATOR.contract_payload()
    assert set(payload["retention_decisions"]) == {str(item) for item in RetentionClass}
    assert payload["project_code_regex"] == PROJECT_CODE_PATTERN.pattern
    assert payload["doc_no_regex"] == DOC_NO_PATTERN.pattern
    assert payload["node_code_regex"] == NODE_CODE_PATTERN.pattern
    assert payload["ext_node_code_regex"] == EXT_NODE_CODE_PATTERN.pattern
    assert payload["any_node_code_regex"] == ANY_NODE_CODE_PATTERN.pattern
    assert NODE_CODE_PATTERN.pattern in ARTIFACT_PATH.read_text(encoding="utf-8")  # 6.2 由 .pattern 派生


def test_check_captures_retention_parameter_change(tmp_path: Path, monkeypatch) -> None:
    """改留存实算结果：指纹变化、生成物变化、--check 退出 1（防手改与漏重跑）。"""
    from evidence_contract import RetentionClass

    monkeypatch.setattr(GENERATOR, "OUTPUT_PATH", ARTIFACT_PATH)
    baseline_fingerprint = GENERATOR.contract_fingerprint()
    altered = dict(GENERATOR._retention_samples())
    altered[RetentionClass.ROUTINE_P] = replace(altered[RetentionClass.ROUTINE_P], cloud_policy="篡改后的留存口径")
    monkeypatch.setattr(GENERATOR, "_retention_samples", lambda: altered)
    assert GENERATOR.contract_fingerprint() != baseline_fingerprint
    assert "篡改后的留存口径" in GENERATOR.render()
    monkeypatch.setattr(sys, "argv", ["gen", "--check"])
    assert GENERATOR.main() == 1


def test_check_captures_regex_change(monkeypatch) -> None:
    """改节点正则：指纹与 6.2 文本随之变化（正则来自编译对象而非手写副本）。"""
    baseline_fingerprint = GENERATOR.contract_fingerprint()
    monkeypatch.setattr(GENERATOR, "NODE_CODE_PATTERN", re.compile(r"^A-CHANGED$"))
    assert GENERATOR.contract_fingerprint() != baseline_fingerprint
    assert "`^A-CHANGED$`" in GENERATOR.render()



def test_b304_logical_path_is_decoupled_from_physical_object_key() -> None:
    """ADR-004：B304 保持六段逻辑路径，云端物理键只能由服务端另行生成。"""
    content = ARTIFACT_PATH.read_text(encoding="utf-8")
    assert "6 段业务逻辑归档相对路径" in content
    assert "B304 不直接作为云端物理对象键" in content
    assert "evidence/{tenant_id}/{project_id}/{session_uuid}{ext}" in content
    assert "6 段对象存储相对对象键" not in content


def test_check_mode_exit_codes(tmp_path: Path, monkeypatch) -> None:
    """--check：一致时退出 0；篡改生成物后退出 1（CI 可用）。"""
    monkeypatch.setattr(GENERATOR, "OUTPUT_PATH", ARTIFACT_PATH)
    monkeypatch.setattr(sys, "argv", ["gen", "--check"])
    assert GENERATOR.main() == 0
    tampered = tmp_path / "tampered.md"
    tampered.write_text(ARTIFACT_PATH.read_text(encoding="utf-8") + "\n手改一行\n", encoding="utf-8")
    monkeypatch.setattr(GENERATOR, "OUTPUT_PATH", tampered)
    assert GENERATOR.main() == 1
