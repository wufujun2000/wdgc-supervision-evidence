"""B1/DEC-005 契约 SSOT 纯函数测试：字典/字段/命名/留存/元数据校验（ADR-002 / DEC-005）。

不依赖数据库与应用设置；任何契约漂移（字典、正则、留存矩阵、命名公式、8 项 DEC-005 修复）在此暴露。
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from evidence_contract import (
    CATEGORY_BY_VOLUME,
    CATEGORY_CODES,
    FIELD_DICTIONARY,
    STAGE_DIRS,
    STAGE_NAMES,
    TOP_INDEX_DIR,
    AttachTag,
    CaptureMode,
    DutyRole,
    MediaEvidenceMeta,
    MediaKind,
    NonListScene,
    RetentionClass,
    build_media_filename,
    build_media_relpath,
    build_nonlist_relpath,
    build_paper_filename,
    build_paper_relpath,
    can_role_satisfy_duty,
    format_shot_time,
    is_valid_ext_node_code,
    is_valid_node_code,
    resolve_retention,
)
from evidence_contract.dictionaries import NON_LIST_DIR, SPECIAL_SCENE_TAGS
from evidence_contract.fields import FIELD_GROUP_SIZES
from evidence_contract.naming import (
    NamingError,
    check_date_dir,
    check_media_filename,
    check_node_category_consistency,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
NODES_215_PATH = REPO_ROOT / "docs" / "04-baseline-data" / "standard_nodes_215_v20261130.json"
SHOT_AT = datetime(2026, 12, 1, 2, 30, 0, 123000, tzinfo=UTC)  # Asia/Shanghai 2026-12-01 10:30:00.123


# ── 字典与履职角色（D-1/D-3/D-5/DEC-005）────────────────────────────────────


def test_category_dictionary_matches_dec003() -> None:
    assert len(CATEGORY_CODES) == 11
    assert CATEGORY_BY_VOLUME[1] == "01" and CATEGORY_BY_VOLUME[11] == "11"
    assert CATEGORY_CODES["03"] == "起重吊装及起重机械安装拆卸工程"  # DEC-003 §三.2 全称
    assert STAGE_NAMES == {"01": "施工准备阶段", "02": "施工过程中", "03": "验收阶段"}
    assert STAGE_DIRS["03"] == "03_验收阶段"
    assert NON_LIST_DIR == "00_非清单影像"
    assert TOP_INDEX_DIR == "99_竣工归档总索引"  # 双 00 裁决：索引目录改 99 前缀
    assert {str(tag) for tag in SPECIAL_SCENE_TAGS} == {"QZ", "GZ", "HW", "YJ", "JC"}  # LZ 论证不触发特殊场景档


def test_duty_role_hierarchy_downward_compatible() -> None:
    assert can_role_satisfy_duty(DutyRole.SA, DutyRole.SA)
    assert not can_role_satisfy_duty(DutyRole.SA, DutyRole.SP)
    assert not can_role_satisfy_duty(DutyRole.SA, DutyRole.SZ)
    assert can_role_satisfy_duty(DutyRole.SP, DutyRole.SA)
    assert can_role_satisfy_duty(DutyRole.SP, DutyRole.SP)
    assert not can_role_satisfy_duty(DutyRole.SP, DutyRole.SZ)
    assert can_role_satisfy_duty(DutyRole.SZ, DutyRole.SA)
    assert can_role_satisfy_duty(DutyRole.SZ, DutyRole.SP)
    assert can_role_satisfy_duty(DutyRole.SZ, DutyRole.SZ)
    assert not can_role_satisfy_duty("OWNER", "SA")


def test_field_dictionary_24_fields_groups() -> None:
    assert len(FIELD_DICTIONARY) == 24
    codes = [field.code for field in FIELD_DICTIONARY]
    assert len(set(codes)) == 24
    assert codes == [
        f"B{i:03d}" for i in list(range(1, 12)) + list(range(101, 107)) + list(range(201, 204)) + list(range(301, 305))
    ]
    for group, size in FIELD_GROUP_SIZES.items():
        assert sum(1 for field in FIELD_DICTIONARY if field.group is group) == size
    assert {field.code for field in FIELD_DICTIONARY if not field.phase1} == {"B201", "B202", "B203"}  # 仅 AI 三项预留


def test_media_meta_aliases_match_dictionary() -> None:
    """schema ↔ 字典同源：MediaEvidenceMeta 的 Bxxx 别名集必须等于 24 项字段字典编码集。"""
    aliases = {field.alias for field in MediaEvidenceMeta.model_fields.values() if field.alias}
    assert aliases == {field.code for field in FIELD_DICTIONARY}


# ── 节点编号（D-1）─────────────────────────────────────────────────────────


@pytest.mark.parametrize("code", ["A-1-1", "A-4-11", "A-11-12", "A-10-9", "A-2-33"])
def test_node_code_accept(code: str) -> None:
    assert is_valid_node_code(code)


@pytest.mark.parametrize(
    "code", ["A-0-1", "A-12-1", "A-1-0", "A-1-01", "A-01-1", "a-1-1", "A-1-E1", "T-00", "A-1-1000", ""]
)
def test_node_code_reject(code: str) -> None:
    assert not is_valid_node_code(code)


@pytest.mark.parametrize("code", ["A-1-E1", "A-4-E12", "A-11-E999"])
def test_ext_node_code_accept(code: str) -> None:
    assert is_valid_ext_node_code(code)


@pytest.mark.parametrize("code", ["A-1-1", "A-1-E0", "A-1-E01", "A-12-E1", "A-1-e1", "T-00"])
def test_ext_node_code_reject(code: str) -> None:
    assert not is_valid_ext_node_code(code)


def test_node_category_consistency() -> None:
    check_node_category_consistency("A-4-11", "04")
    check_node_category_consistency("A-4-E1", "04")
    check_node_category_consistency("T-00", "00")
    with pytest.raises(NamingError):
        check_node_category_consistency("A-4-11", "01")  # 册号↔类别不一致
    with pytest.raises(NamingError):
        check_node_category_consistency("T-00", "01")  # T-00 只能配 00


# ── 命名公式、毫秒防撞序号与 DEC-005 修复（D-5）──────────────────────────────


def test_format_shot_time_uses_asia_shanghai_ms_and_seq() -> None:
    assert format_shot_time(SHOT_AT) == "20261201103000123"  # UTC+8 ＋ 毫秒 17 位
    assert format_shot_time(SHOT_AT, seq=1) == "20261201103000123-01"
    with pytest.raises(NamingError):
        format_shot_time(datetime(2026, 12, 1, 10, 30, 0))  # naive 时间拒绝
    with pytest.raises(NamingError):
        format_shot_time(SHOT_AT, seq=0)


def test_build_media_filename_formula_and_p_hazard_video_unlock() -> None:
    name = build_media_filename(
        project_code="PRJ-2026-A1B2C3D4",
        category_code="01",
        stage_code="02",
        node_code="A-1-9",
        capture_mode=CaptureMode.VIDEO_PLUS_PHOTO,
        shot_at=SHOT_AT,
        media=MediaKind.VIDEO,
        tag=AttachTag.EMERGENCY,
        seq=2,
    )
    assert name == "PRJ-2026-A1B2C3D4_01_02_A-1-9_V_20261201103000123-02_YJ.MP4"
    photo = build_media_filename(
        project_code="PRJ-2026-A1B2C3D4",
        category_code="01",
        stage_code="03",
        node_code="A-1-13",
        capture_mode=CaptureMode.PHOTO_ONLY,
        shot_at=SHOT_AT,
        media=MediaKind.PHOTO,
    )
    assert photo == "PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261201103000123.JPG"
    # DEC-005：P 类节点标记隐患/险情/应急时解锁 .MP4 视频上传
    p_hazard_video = build_media_filename(
        project_code="PRJ-2026-A1B2C3D4",
        category_code="01",
        stage_code="02",
        node_code="A-1-10",
        capture_mode=CaptureMode.PHOTO_ONLY,
        shot_at=SHOT_AT,
        media=MediaKind.VIDEO,
        tag=AttachTag.RECTIFY_BEFORE,
    )
    assert p_hazard_video == "PRJ-2026-A1B2C3D4_01_02_A-1-10_P_20261201103000123_QZ.MP4"


def test_check_date_dir_rejects_invalid_calendar_day() -> None:
    assert check_date_dir("20261201") == "20261201"
    with pytest.raises(NamingError):
        check_date_dir("20261340")  # 非法月日
    with pytest.raises(NamingError):
        check_date_dir("2026-12-01")  # 非八位数字


def test_check_media_filename_whitelist_and_suffix() -> None:
    assert (
        check_media_filename(
            "PRJ-2026-A1B2C3D4_01_02_A-1-9_V_20261201103000123_YJ.MP4", MediaKind.VIDEO
        ).endswith(".MP4")
    )
    assert check_media_filename("PRJ-2026-A1B2C3D4_01_02_A-1-9_A.0.6-2026-0118.JPG", MediaKind.PAPER).endswith(".JPG")
    assert check_media_filename("PRJ-2026-A1B2C3D4_01_02_A-1-9_A.0.6-2026-0118.pdf", MediaKind.PAPER).endswith(".pdf")
    with pytest.raises(NamingError):
        check_media_filename("x.MP4", MediaKind.PHOTO)  # 后缀与 B006 不一致
    with pytest.raises(NamingError):
        check_media_filename("../x.JPG", MediaKind.PHOTO)  # 路径分隔符
    with pytest.raises(NamingError):
        check_media_filename("a..b.JPG", MediaKind.PHOTO)  # 连续点号拦截
    with pytest.raises(NamingError):
        check_media_filename("x y.JPG", MediaKind.PHOTO)  # 空格非白名单


def test_build_media_filename_rejections_and_relpath_guards() -> None:
    base = {
        "project_code": "PRJ-2026-A1B2C3D4",
        "category_code": "01",
        "stage_code": "02",
        "node_code": "A-1-9",
        "capture_mode": CaptureMode.PHOTO_ONLY,
        "shot_at": SHOT_AT,
        "media": MediaKind.PHOTO,
    }
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "project_code": "prj-2026-bad"})  # 小写拒绝
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "project_code": "PRJ-2026-A1B2C3D4/../x"})  # 路径注入
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "category_code": "12"})  # 类别越界
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "media": MediaKind.VIDEO})  # 常规无隐患 P 节点禁视频
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "node_code": "A-1-9", "category_code": "02"})  # 册号↔类别不一致
    with pytest.raises(NamingError, match="build_nonlist_relpath"):  # 不再 KeyError 崩溃
        build_media_relpath(
            project_code="PRJ-2026-A1B2C3D4",
            category_code="00",
            stage_code="02",
            node_code="T-00",
            capture_mode=CaptureMode.PHOTO_ONLY,
            shot_at=SHOT_AT,
            media=MediaKind.PHOTO,
        )
    with pytest.raises(NamingError, match="build_nonlist_relpath"):
        build_paper_relpath(
            project_code="PRJ-2026-A1B2C3D4",
            category_code="00",
            stage_code="02",
            node_code="T-00",
            doc_no="A.0.6",
            day=SHOT_AT,
        )


def test_build_paper_and_relpaths_dot_doc_no() -> None:
    # 一期相机翻拍默认 .JPG，支持国标点号表号 A.0.6
    paper_jpg = build_paper_filename(
        project_code="PRJ-2026-A1B2C3D4", category_code="01", stage_code="02", node_code="A-1-9", doc_no="A.0.6-2026-0118"
    )
    assert paper_jpg == "PRJ-2026-A1B2C3D4_01_02_A-1-9_A.0.6-2026-0118.JPG"
    paper_pdf = build_paper_filename(
        project_code="TJ-2026-0001", category_code="01", stage_code="02", node_code="A-1-9", doc_no="A.0.3", ext="pdf"
    )
    assert paper_pdf == "TJ-2026-0001_01_02_A-1-9_A.0.3.pdf"

    rel = build_media_relpath(
        project_code="PRJ-2026-A1B2C3D4",
        category_code="01",
        stage_code="03",
        node_code="A-1-13",
        capture_mode=CaptureMode.PHOTO_ONLY,
        shot_at=SHOT_AT,
        media=MediaKind.PHOTO,
    )
    assert (
        str(rel)
        == "PRJ-2026-A1B2C3D4/01_基坑工程/03_验收阶段/20261201/photo/PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261201103000123.JPG"
    )
    paper_rel = build_paper_relpath(
        project_code="PRJ-2026-A1B2C3D4",
        category_code="01",
        stage_code="02",
        node_code="A-1-9",
        doc_no="A.0.6-2026-0118",
        day=SHOT_AT,
    )
    assert str(paper_rel).endswith("/20261201/paper/PRJ-2026-A1B2C3D4_01_02_A-1-9_A.0.6-2026-0118.JPG")


def test_build_nonlist_relpath_dual_zero() -> None:
    rel = build_nonlist_relpath(
        project_code="PRJ-2026-A1B2C3D4",
        scene=NonListScene.CROSS_CATEGORY_DRILL,
        stage_code="02",
        shot_at=SHOT_AT,
        media=MediaKind.PHOTO,
        tag=AttachTag.EMERGENCY,
    )
    assert str(rel) == (
        "PRJ-2026-A1B2C3D4/00_非清单影像/跨类别应急演练/20261201/photo/PRJ-2026-A1B2C3D4_00_02_T-00_P_20261201103000123_YJ.JPG"
    )
    paper_rel = build_nonlist_relpath(
        project_code="PRJ-2026-A1B2C3D4",
        scene=NonListScene.ACCIDENT_FORENSIC,
        stage_code="03",
        shot_at=SHOT_AT,
        media=MediaKind.PAPER,
        doc_no="SG.2026-0007",
    )
    assert "/00_非清单影像/事故调查取证/20261201/paper/" in str(paper_rel)
    with pytest.raises(NamingError):
        build_nonlist_relpath(
            project_code="PRJ-2026-A1B2C3D4",
            scene=NonListScene.GENERAL_INSPECTION,
            stage_code="01",
            shot_at=SHOT_AT,
            media=MediaKind.PAPER,
        )


# ── 对象级留存三维规则（四档有效，删除 MONITOR_RAW，00非清单不降档）──────────────


def test_retention_four_tiers_and_no_monitor_raw() -> None:
    assert [c.value for c in RetentionClass] == ["special_scene", "v_node", "acceptance_stage", "routine_p"]
    assert not hasattr(RetentionClass, "MONITOR_RAW")

    # 特殊场景标识优先于 V/阶段
    assert (
        resolve_retention(
            capture_mode=CaptureMode.VIDEO_PLUS_PHOTO, stage_code="03", tags={AttachTag.RECTIFY_BEFORE}
        ).retention_class
        is RetentionClass.SPECIAL_SCENE
    )
    # 00_非清单影像即使无 tag 也强制入特殊场景档，防止误降档至 3 年
    assert (
        resolve_retention(
            capture_mode=CaptureMode.PHOTO_ONLY, stage_code="02", category_code="00"
        ).retention_class
        is RetentionClass.SPECIAL_SCENE
    )
    assert (
        resolve_retention(
            capture_mode=CaptureMode.PHOTO_ONLY,
            stage_code="02",
            nonlist_scene=NonListScene.GENERAL_INSPECTION,
        ).retention_class
        is RetentionClass.SPECIAL_SCENE
    )
    # V 类优先于 03 验收
    v_decision = resolve_retention(capture_mode=CaptureMode.VIDEO_PLUS_PHOTO, stage_code="03")
    assert v_decision.retention_class is RetentionClass.V_NODE
    assert v_decision.archive_policy.value == "permanent"
    # 03 验收 P 类照片 5 年加保
    acc = resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code="03")
    assert acc.retention_class is RetentionClass.ACCEPTANCE
    assert acc.lifecycle_plus_years == 5 and acc.auto_delete_forbidden
    # 普通 P：竣工后 3 年，四档均禁止自动静默删除（auto_delete_forbidden=True）
    routine = resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code="01")
    assert routine.retention_class is RetentionClass.ROUTINE_P
    assert routine.post_completion_years == 3 and routine.auto_delete_forbidden
    for decision in (v_decision, acc, routine):
        assert decision.worm_object_level and decision.auto_delete_forbidden
    for bad_stage in ("3", "", "04"):
        with pytest.raises(ValueError, match="非法施工阶段编码"):
            resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code=bad_stage)


# ── 元数据校验模型（D-4 / DEC-005 全字段与 B304 一致性）────────────────────────


def _valid_meta() -> dict:
    return {
        "B001": "PRJ-2026-A1B2C3D4",
        "B002": "01",
        "B003": "03",
        "B004": "A-1-13",
        "B005": "P",
        "B006": "photo",
        "B007": SHOT_AT,
        "B008": "EMP-A1B2C3D4",
        "B009": "A.0.6-2026-0118,B.0.1-2026-0032",
        "B010": "深基坑支护体系施工及验收关键工序风险监控",
        "B011": "123e4567-e89b-42d3-a456-426614174000",
        "B301": "a" * 64,
        "B302": datetime(2026, 12, 1, 3, 0, 0, 500000, tzinfo=UTC),
        "B303": "EMP-B2C3D4E5",
        "B304": "PRJ-2026-A1B2C3D4/01_基坑工程/03_验收阶段/20261201/photo/PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261201103000123.JPG",
    }


def test_media_meta_valid_full_and_now_utc_ms_normalization() -> None:
    now_dt = datetime(2026, 12, 1, 2, 30, 0, 123456, tzinfo=UTC)  # 模拟 datetime.now(UTC) 含微秒
    meta = MediaEvidenceMeta(**{**_valid_meta(), "B007": now_dt, "B105": "无"})
    assert meta.node_code == "A-1-13" and meta.capture_mode is CaptureMode.PHOTO_ONLY
    assert meta.shot_at.microsecond == 123000  # 截断归一到毫秒
    assert meta.rectify_flag is None  # B105 "无"/空串归一为 None
    assert meta.compute_retention().retention_class is RetentionClass.ACCEPTANCE
    assert meta.ai_risk_labels is None


def test_media_meta_accepts_all_215_standard_node_risk_descs() -> None:
    """DEC-005 B010 校验：215/215 条标准节点原文 risk_desc 必须全部通过 MediaEvidenceMeta。"""
    raw = json.loads(NODES_215_PATH.read_text(encoding="utf-8"))
    nodes = raw["nodes"] if isinstance(raw, dict) and "nodes" in raw else raw
    assert len(nodes) == 215
    base = _valid_meta()
    for node in nodes:
        meta = MediaEvidenceMeta(**{**base, "B010": node["risk_desc"]})
        assert len(meta.core_risk_brief) <= 256


def test_media_meta_p_hazard_video_and_paper_camera_jpg() -> None:
    # P 类节点报隐患允许上传 .MP4 且自动算 SPECIAL_SCENE 永久留存
    p_vid = MediaEvidenceMeta(
        **{
            **_valid_meta(),
            "B003": "02",
            "B006": "video",
            "B105": "QZ",
            "B304": "PRJ-2026-A1B2C3D4/01_基坑工程/02_施工过程中/20261201/video/PRJ-2026-A1B2C3D4_01_02_A-1-13_P_20261201103000123_QZ.MP4",
        }
    )
    assert p_vid.compute_retention().retention_class is RetentionClass.SPECIAL_SCENE

    # 纸质单据允许相机翻拍 .JPG 与点号表号
    paper = MediaEvidenceMeta(
        **{
            **_valid_meta(),
            "B003": "02",
            "B006": "paper",
            "B304": "PRJ-2026-A1B2C3D4/01_基坑工程/02_施工过程中/20261201/paper/PRJ-2026-A1B2C3D4_01_02_A-1-13_A.0.6-2026-0118.JPG",
        }
    )
    assert paper.media_kind is MediaKind.PAPER


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"B001": "bad_code"}, "B001"),
        ({"B004": "A-1-01"}, "B004"),
        ({"B004": "A-2-1"}, "所属类别"),  # 册号↔类别不一致
        ({"B007": datetime(2026, 12, 1, 10, 30, 0)}, "时区"),  # naive 拒绝
        ({"B009": "A06 2026"}, "B009"),  # 空格非法
        ({"B009": "A..0.6"}, "B009"),  # 连续点号拒绝
        ({"B010": "超" * 257}, "B010"),  # >256 拒绝
        ({"B101": "91.0,200.0"}, "B101"),
        ({"B104": "长" * 51}, "B104"),
        ({"B202": 1.5}, "B202"),
        ({"B301": "A" * 64}, "B301"),
        ({"B304": "../etc/passwd"}, "B304"),
        ({"B304": "PRJ-2026-A1B2C3D4/02_模板工程及支撑体系/03_验收阶段/20261201/photo/PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261201103000123.JPG"}, "B304"),
        ({"B304": "PRJ-2026-A1B2C3D4/01_基坑工程/03_验收阶段/20261201/video/PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261201103000123.JPG"}, "B304"),
        ({"B304": "PRJ-2026-A1B2C3D4/01_基坑工程/02_施工过程中/20261201/photo/PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261201103000123.JPG"}, "第三段"),
        ({"B304": "PRJ-2026-A1B2C3D4/01_基坑工程/03_验收阶段/20261202/photo/PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261202103000123.JPG"}, "本地日期"),
        ({"B304": "PRJ-2026-A1B2C3D4/01_基坑工程/03_验收阶段/20261201/photo/PRJ-2026-A1B2C3D4_01_03_A-1-13_P_20261201103000123.MP4"}, "后缀"),
        # 文件名内部节点与 B004 不一致
        ({"B304": "PRJ-2026-A1B2C3D4/01_基坑工程/03_验收阶段/20261201/photo/PRJ-2026-A1B2C3D4_01_03_A-1-1_P_20261201103000123.JPG"}, "头字段"),
    ],
)
def test_media_meta_rejections(patch: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        MediaEvidenceMeta(**{**_valid_meta(), **patch})


def test_media_meta_nonlist_zero_category() -> None:
    meta = MediaEvidenceMeta(
        **{
            **_valid_meta(),
            "B002": "00",
            "B003": "02",
            "B004": "T-00",
            "B105": "",
            "nonlist_scene": NonListScene.GENERAL_INSPECTION,
            "B304": "PRJ-2026-A1B2C3D4/00_非清单影像/综合督查/20261201/photo/PRJ-2026-A1B2C3D4_00_02_T-00_P_20261201103000123_JC.JPG",
        }
    )
    assert meta.category_code == "00"
    assert meta.compute_retention().retention_class is RetentionClass.SPECIAL_SCENE
    with pytest.raises(ValidationError, match="三类非清单场景"):
        MediaEvidenceMeta(
            **{
                **_valid_meta(),
                "B002": "00",
                "B003": "02",
                "B004": "T-00",
                "B304": "PRJ-2026-A1B2C3D4/00_非清单影像/其他场景/20261201/photo/PRJ-2026-A1B2C3D4_00_02_T-00_P_20261201103000123.JPG",
            }
        )
    with pytest.raises(ValidationError):  # T-00 配 01 类被拒
        MediaEvidenceMeta(**{**_valid_meta(), "B004": "T-00"})
