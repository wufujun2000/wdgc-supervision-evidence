"""B1 契约 SSOT 纯函数测试：字典/字段/命名/留存/元数据校验（ADR-002 D-1~D-5）。

不依赖数据库与应用设置；任何契约漂移（字典、正则、留存矩阵、命名公式）在此暴露。
"""

from datetime import UTC, datetime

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
    MediaEvidenceMeta,
    MediaKind,
    NonListScene,
    RetentionClass,
    build_media_filename,
    build_media_relpath,
    build_nonlist_relpath,
    build_paper_filename,
    build_paper_relpath,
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

SHOT_AT = datetime(2026, 12, 1, 2, 30, 0, 123000, tzinfo=UTC)  # Asia/Shanghai 2026-12-01 10:30:00.123


# ── 字典（D-1/D-3/D-5）────────────────────────────────────────────────


def test_category_dictionary_matches_dec003() -> None:
    assert len(CATEGORY_CODES) == 11
    assert CATEGORY_BY_VOLUME[1] == "01" and CATEGORY_BY_VOLUME[11] == "11"
    assert CATEGORY_CODES["03"] == "起重吊装及起重机械安装拆卸工程"  # DEC-003 §三.2 全称
    assert STAGE_NAMES == {"01": "施工准备阶段", "02": "施工过程中", "03": "验收阶段"}
    assert STAGE_DIRS["03"] == "03_验收阶段"
    assert NON_LIST_DIR == "00_非清单影像"
    assert TOP_INDEX_DIR == "99_竣工归档总索引"  # 双 00 裁决：索引目录改 99 前缀
    assert {str(tag) for tag in SPECIAL_SCENE_TAGS} == {"QZ", "GZ", "HW", "YJ", "JC"}  # LZ 论证不触发特殊场景档


def test_field_dictionary_24_fields_groups() -> None:
    assert len(FIELD_DICTIONARY) == 24
    codes = [field.code for field in FIELD_DICTIONARY]
    assert len(set(codes)) == 24
    assert codes == [f"B{i:03d}" for i in list(range(1, 12)) + list(range(101, 107)) + list(range(201, 204)) + list(range(301, 305))]
    for group, size in FIELD_GROUP_SIZES.items():
        assert sum(1 for field in FIELD_DICTIONARY if field.group is group) == size
    assert {field.code for field in FIELD_DICTIONARY if not field.phase1} == {"B201", "B202", "B203"}  # 仅 AI 三项预留


def test_media_meta_aliases_match_dictionary() -> None:
    """schema ↔ 字典同源：MediaEvidenceMeta 的别名集必须等于字段字典编码集。"""
    aliases = {field.alias for field in MediaEvidenceMeta.model_fields.values()}
    assert aliases == {field.code for field in FIELD_DICTIONARY}


# ── 节点编号（D-1）────────────────────────────────────────────────────


@pytest.mark.parametrize("code", ["A-1-1", "A-4-11", "A-11-12", "A-10-9", "A-2-33"])
def test_node_code_accept(code: str) -> None:
    assert is_valid_node_code(code)


@pytest.mark.parametrize("code", ["A-0-1", "A-12-1", "A-1-0", "A-1-01", "A-01-1", "a-1-1", "A-1-E1", "T-00", "A-1-1000", ""])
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


# ── 命名公式与防注入（D-5）────────────────────────────────────────────


def test_format_shot_time_uses_asia_shanghai() -> None:
    assert format_shot_time(SHOT_AT) == "20261201103000"  # UTC+8
    with pytest.raises(NamingError):
        format_shot_time(datetime(2026, 12, 1, 10, 30, 0))  #  naive 时间拒绝


def test_build_media_filename_formula() -> None:
    name = build_media_filename(
        project_code="TJ-2026-0001",
        category_code="01",
        stage_code="02",
        node_code="A-1-9",
        capture_mode=CaptureMode.VIDEO_PLUS_PHOTO,
        shot_at=SHOT_AT,
        media=MediaKind.VIDEO,
        tag=AttachTag.EMERGENCY,
    )
    assert name == "TJ-2026-0001_01_02_A-1-9_V_20261201103000_YJ.MP4"
    photo = build_media_filename(
        project_code="TJ-2026-0001",
        category_code="01",
        stage_code="03",
        node_code="A-1-13",
        capture_mode=CaptureMode.PHOTO_ONLY,
        shot_at=SHOT_AT,
        media=MediaKind.PHOTO,
    )
    assert photo == "TJ-2026-0001_01_03_A-1-13_P_20261201103000.JPG"


def test_check_date_dir_rejects_invalid_calendar_day() -> None:
    assert check_date_dir("20261201") == "20261201"
    with pytest.raises(NamingError):
        check_date_dir("20261340")  # 非法月日
    with pytest.raises(NamingError):
        check_date_dir("2026-12-01")  # 非八位数字


def test_check_media_filename_whitelist_and_suffix() -> None:
    assert check_media_filename("TJ-2026-0001_01_02_A-1-9_V_20261201103000_YJ.MP4", MediaKind.VIDEO).endswith(".MP4")
    with pytest.raises(NamingError):
        check_media_filename("x.MP4", MediaKind.PHOTO)  # 后缀与 B006 不一致
    with pytest.raises(NamingError):
        check_media_filename("../x.JPG", MediaKind.PHOTO)  # 路径分隔符
    with pytest.raises(NamingError):
        check_media_filename("x y.JPG", MediaKind.PHOTO)  # 空格非白名单


def test_build_media_filename_rejections() -> None:
    base = {
        "project_code": "TJ-2026-0001",
        "category_code": "01",
        "stage_code": "02",
        "node_code": "A-1-9",
        "capture_mode": CaptureMode.PHOTO_ONLY,
        "shot_at": SHOT_AT,
        "media": MediaKind.PHOTO,
    }
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "project_code": "tj-2026-0001"})  # 项目编码格式
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "project_code": "TJ-2026-0001/../x"})  # 路径注入
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "category_code": "12"})  # 类别越界
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "media": MediaKind.VIDEO})  # P 节点禁视频
    with pytest.raises(NamingError):
        build_media_filename(**{**base, "node_code": "A-1-9", "category_code": "02"})  # 册号↔类别不一致


def test_build_paper_and_relpaths() -> None:
    paper = build_paper_filename(
        project_code="TJ-2026-0001", category_code="01", stage_code="02", node_code="A-1-9", doc_no="A06-2026-0118"
    )
    assert paper == "TJ-2026-0001_01_02_A-1-9_A06-2026-0118.pdf"
    rel = build_media_relpath(
        project_code="TJ-2026-0001",
        category_code="01",
        stage_code="03",
        node_code="A-1-13",
        capture_mode=CaptureMode.PHOTO_ONLY,
        shot_at=SHOT_AT,
        media=MediaKind.PHOTO,
    )
    assert str(rel) == "TJ-2026-0001/01_基坑工程/03_验收阶段/20261201/photo/TJ-2026-0001_01_03_A-1-13_P_20261201103000.JPG"
    paper_rel = build_paper_relpath(
        project_code="TJ-2026-0001", category_code="01", stage_code="02", node_code="A-1-9", doc_no="A06-2026-0118", day=SHOT_AT
    )
    assert str(paper_rel).endswith("/20261201/paper/TJ-2026-0001_01_02_A-1-9_A06-2026-0118.pdf")


def test_build_nonlist_relpath_dual_zero() -> None:
    rel = build_nonlist_relpath(
        project_code="TJ-2026-0001",
        scene=NonListScene.CROSS_CATEGORY_DRILL,
        stage_code="02",
        shot_at=SHOT_AT,
        media=MediaKind.PHOTO,
        tag=AttachTag.EMERGENCY,
    )
    assert str(rel) == (
        "TJ-2026-0001/00_非清单影像/跨类别应急演练/20261201/photo/TJ-2026-0001_00_02_T-00_P_20261201103000_YJ.JPG"
    )
    paper_rel = build_nonlist_relpath(
        project_code="TJ-2026-0001",
        scene=NonListScene.ACCIDENT_FORENSIC,
        stage_code="03",
        shot_at=SHOT_AT,
        media=MediaKind.PAPER,
        doc_no="SG-2026-0007",
    )
    assert "/00_非清单影像/事故调查取证/20261201/paper/" in str(paper_rel)
    with pytest.raises(NamingError):
        build_nonlist_relpath(  # 非清单纸质必须给单据编号
            project_code="TJ-2026-0001",
            scene=NonListScene.GENERAL_INSPECTION,
            stage_code="01",
            shot_at=SHOT_AT,
            media=MediaKind.PAPER,
        )


# ── 对象级留存三维规则（D-2）──────────────────────────────────────────


def test_retention_priority_matrix() -> None:
    # 特殊场景标识优先于 V/阶段（V 节点上的整改前照片仍按特殊场景档）
    assert resolve_retention(
        capture_mode=CaptureMode.VIDEO_PLUS_PHOTO, stage_code="03", tags={AttachTag.RECTIFY_BEFORE}
    ).retention_class is RetentionClass.SPECIAL_SCENE
    # V 类优先于 03 验收（V 节点恰在验收阶段仍按 V 档，且企业永久归档）
    v_decision = resolve_retention(capture_mode=CaptureMode.VIDEO_PLUS_PHOTO, stage_code="03")
    assert v_decision.retention_class is RetentionClass.V_NODE
    assert v_decision.archive_policy.value == "permanent"
    # 选项 B：03 验收 P 类照片 5 年加保，不得 3 年销毁
    acc = resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code="03")
    assert acc.retention_class is RetentionClass.ACCEPTANCE
    assert acc.lifecycle_plus_years == 5 and acc.auto_delete_forbidden
    # 普通 P：竣工后 3 年，审批销毁
    routine = resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code="01")
    assert routine.retention_class is RetentionClass.ROUTINE_P
    assert routine.post_completion_years == 3 and not routine.auto_delete_forbidden
    # 事故取证无标识也命中特殊场景档；监控原始视频单列
    assert resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code="02", accident_forensic=True).retention_class is RetentionClass.SPECIAL_SCENE
    assert resolve_retention(capture_mode=CaptureMode.VIDEO_PLUS_PHOTO, stage_code="02", monitor_raw=True).retention_class is RetentionClass.MONITOR_RAW
    # 全档位 WORM 均为对象级（监控原始视频除外：本地循环不入云端）
    for decision in (v_decision, acc, routine):
        assert decision.worm_object_level
    # 非法施工阶段编码不得静默降档为 3 年 ROUTINE_P（M4）
    for bad_stage in ("3", "", "04"):
        with pytest.raises(ValueError, match="非法施工阶段编码"):
            resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code=bad_stage)


# ── 元数据校验模型（D-4）──────────────────────────────────────────────


def _valid_meta() -> dict:
    return {
        "B001": "TJ-2026-0001",
        "B002": "01",
        "B003": "03",
        "B004": "A-1-13",
        "B005": "P",
        "B006": "photo",
        "B007": SHOT_AT,
        "B008": "JL-0086",
        "B009": "A06-2026-0118,B01-2026-0032",
        "B010": "支护验收缺项",
        "B011": "123e4567-e89b-42d3-a456-426614174000",
        "B301": "a" * 64,
        "B302": datetime(2026, 12, 1, 3, 0, 0, 500000, tzinfo=UTC),
        "B303": "JL-0102",
        "B304": "TJ-2026-0001/01_基坑工程/03_验收阶段/20261201/photo/TJ-2026-0001_01_03_A-1-13_P_20261201103000.JPG",
    }


def test_media_meta_valid_full() -> None:
    meta = MediaEvidenceMeta(**_valid_meta())
    assert meta.node_code == "A-1-13" and meta.capture_mode is CaptureMode.PHOTO_ONLY
    assert meta.ai_risk_labels is None  # AI 预留可空


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"B001": "PRJ-2026-0001"}, "B001"),
        ({"B004": "A-1-01"}, "B004"),
        ({"B004": "A-2-1"}, "所属类别"),  # 册号↔类别不一致（01 类挂 A-2）
        ({"B007": datetime(2026, 12, 1, 10, 30, 0, 123456, tzinfo=UTC)}, "毫秒"),  # 微秒非毫秒整数倍
        ({"B007": datetime(2026, 12, 1, 10, 30, 0)}, "时区"),  # naive
        ({"B009": "A06 2026"}, "B009"),  # 空格非法
        ({"B010": "超" * 21}, "B010"),  # ≤20 字
        ({"B101": "91.0,200.0"}, "B101"),  # 纬度越界
        ({"B104": "长" * 51}, "B104"),  # ≤50 字
        ({"B202": 1.5}, "B202"),  # 置信度 0~1
        ({"B301": "A" * 64}, "B301"),  # 大写拒绝
        ({"B304": "../etc/passwd"}, "B304"),  # 路径越界
        ({"B304": "TJ-2026-0001/02_模板工程及支撑体系/03_验收阶段/20261201/photo/x.JPG"}, "B304"),  # 类别目录与 B002 不符
        ({"B304": "TJ-2026-0001/01_基坑工程/03_验收阶段/20261201/video/x.JPG"}, "B304"),  # 介质目录与 B006 不符
        (  # 第三段阶段目录与 B003 不符
            {"B304": "TJ-2026-0001/01_基坑工程/02_施工过程中/20261201/photo/TJ-2026-0001_01_03_A-1-13_P_20261201103000.JPG"},
            "第三段",
        ),
        (  # 第四段非法日历日（20261340）
            {"B304": "TJ-2026-0001/01_基坑工程/03_验收阶段/20261340/photo/TJ-2026-0001_01_03_A-1-13_P_20261201103000.JPG"},
            "日期",
        ),
        (  # 第五段后缀与 B006 不符（photo 却 .MP4）
            {"B304": "TJ-2026-0001/01_基坑工程/03_验收阶段/20261201/photo/TJ-2026-0001_01_03_A-1-13_P_20261201103000.MP4"},
            "后缀",
        ),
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
            "B105": None,
            "B304": "TJ-2026-0001/00_非清单影像/综合督查/20261201/photo/TJ-2026-0001_00_02_T-00_P_20261201103000_JC.JPG",
        }
    )
    assert meta.category_code == "00"
    with pytest.raises(ValidationError, match="三类非清单场景"):  # 00 目录第三段必须是固定场景
        MediaEvidenceMeta(
            **{
                **_valid_meta(),
                "B002": "00",
                "B003": "02",
                "B004": "T-00",
                "B304": "TJ-2026-0001/00_非清单影像/其他场景/20261201/photo/TJ-2026-0001_00_02_T-00_P_20261201103000.JPG",
            }
        )
    with pytest.raises(ValidationError):  # T-00 配 01 类被拒
        MediaEvidenceMeta(**{**_valid_meta(), "B004": "T-00"})
