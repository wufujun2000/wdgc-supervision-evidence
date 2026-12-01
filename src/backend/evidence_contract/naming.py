"""D1 拍板命名公式与防路径注入（ADR-002 D-5）：文件名、目录、日目录、paper 单据。

公式（DEC-003 §二.5 采信）：
- 影像文件：``{B001}_{B002}_{B003}_{B004}_{B005}_{yyyyMMddHHmmss}[_{附加标识}].{JPG|MP4}``
- 纸质单据：``{B001}_{B002}_{B003}_{B004}_{单据编号}.pdf``
- 目录：``{项目编码}/{类别目录}/{阶段目录}/{YYYYMMDD}/{photo|video|paper}/``
- 非清单：``{项目编码}/00_非清单影像/{三类子目录}/{YYYYMMDD}/{photo|video|paper}/``

时间口径：文件名时间戳为拍摄地本地时间（Asia/Shanghai，中国全境单一UTC+8）格式化，
仅用于人读排序；元数据 B007/B302 一律存 UTC 毫秒，两者不混用。
"""

import re
from datetime import datetime
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

from evidence_contract.dictionaries import (
    CATEGORY_BY_VOLUME,
    CATEGORY_CODES,
    CATEGORY_DIRS,
    MEDIA_EXTENSIONS,
    NON_LIST_DIR,
    STAGE_DIRS,
    T00_NODE_CODE,
    AttachTag,
    CaptureMode,
    MediaKind,
    NonListScene,
)

# ---------------------------------------------------------------------------
# 段级正则（白名单制；任何一段不匹配即拒绝，杜绝路径注入）
# ---------------------------------------------------------------------------

PROJECT_CODE_PATTERN = re.compile(r"^TJ-\d{4}-\d{4}$")  # B001：TJ-YYYY-NNNN
NODE_CODE_PATTERN = re.compile(r"^A-(?:[1-9]|1[01])-(?:[1-9]|[1-9]\d{1,2})$")  # A-册-序（册1~11，序1~999，无前导零）
EXT_NODE_CODE_PATTERN = re.compile(r"^A-(?:[1-9]|1[01])-E(?:[1-9]|[1-9]\d{1,2})$")  # A-册-E序（租户扩展）
ANY_NODE_CODE_PATTERN = re.compile(r"^(?:A-(?:[1-9]|1[01])-(?:E)?(?:[1-9]|[1-9]\d{1,2})|T-00)$")
DOC_NO_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$")  # 单据编号段
DATE_DIR_PATTERN = re.compile(r"^\d{8}$")  # YYYYMMDD 日目录
FILENAME_SEGMENT_PATTERN = re.compile(r"[A-Za-z0-9.-]+")  # 文件名段白名单
FILENAME_PATTERN = re.compile(r"[A-Za-z0-9._-]+")  # 完整文件名白名单（含公式分隔符 _）
STAGE_CODE_PATTERN = re.compile(r"^0[1-3]$")  # B003 阶段编码
SHOT_TIME_FORMAT = "%Y%m%d%H%M%S"
LOCAL_TZ = ZoneInfo("Asia/Shanghai")

NON_LIST_SCENES_SET = frozenset(NonListScene)


class NamingError(ValueError):
    """命名契约校验失败（非法段、注入字符、介质/形态不一致等）。"""


def is_valid_node_code(code: str) -> bool:
    """平台标准节点编号 A-册-序（D-1）。"""
    return bool(NODE_CODE_PATTERN.match(code))


def is_valid_ext_node_code(code: str) -> bool:
    """租户扩展节点编号 A-册-E序（D-1/D-6）。"""
    return bool(EXT_NODE_CODE_PATTERN.match(code))


def node_code_volume(code: str) -> int:
    """取节点编号册号（A-4-11→4，A-4-E1→4，T-00 非法）。"""
    if not ANY_NODE_CODE_PATTERN.match(code) or code == T00_NODE_CODE:
        raise NamingError(f"非法节点编号: {code!r}")
    return int(code.split("-")[1])


def check_node_category_consistency(node_code: str, category_code: str) -> None:
    """B002 与 B004 同构校验：标准/扩展节点册号必须映射到所属危大类（T-00 只能配 00）。"""
    if node_code == T00_NODE_CODE:
        if category_code != "00":
            raise NamingError(f"T-00 非清单影像的 B002 必须为 00，收到 {category_code!r}")
        return
    volume = node_code_volume(node_code)
    expected = str(CATEGORY_BY_VOLUME[volume])
    if category_code != expected:
        raise NamingError(f"节点 {node_code} 所属类别应为 {expected}，收到 {category_code!r}")


def _require(pattern: re.Pattern[str], value: str, label: str) -> str:
    if not pattern.match(value):
        raise NamingError(f"{label} 非法: {value!r}")
    return value


def check_filename_segment(value: str, label: str) -> str:
    """文件名段白名单：仅字母/数字/点/连字符；禁中文、空格、路径分隔符与相对路径段。"""
    if not value or len(value) > 64:
        raise NamingError(f"{label} 为空或超长: {value!r}")
    if value in {".", ".."} or value.startswith(".") or value.endswith("."):
        raise NamingError(f"{label} 含相对路径或首尾点: {value!r}")
    if not FILENAME_SEGMENT_PATTERN.fullmatch(value):
        raise NamingError(f"{label} 含白名单外字符（中文/空格/分隔符等）: {value!r}")
    return value


def check_date_dir(value: str, label: str = "日目录") -> str:
    """YYYYMMDD 日目录校验：格式八位数字且必须是真实日历日（拒绝 20261340 类）。"""
    if not DATE_DIR_PATTERN.match(value):
        raise NamingError(f"{label} 须为 YYYYMMDD: {value!r}")
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError as exc:
        raise NamingError(f"{label} 不是合法日期: {value!r}") from exc
    return value


def check_media_filename(filename: str, media: MediaKind, label: str = "文件名") -> str:
    """存储路径末段校验：白名单字符＋后缀必须与 B006 介质一致（photo→.JPG/video→.MP4/paper→.pdf）。"""
    if not filename or len(filename) > 255:
        raise NamingError(f"{label} 为空或超长: {filename!r}")
    if filename in {".", ".."} or filename.startswith(".") or filename.endswith("."):
        raise NamingError(f"{label} 含相对路径或首尾点: {filename!r}")
    if not FILENAME_PATTERN.fullmatch(filename):
        raise NamingError(f"{label} 含白名单外字符（中文/空格/分隔符等）: {filename!r}")
    extension = MEDIA_EXTENSIONS[media][0]
    if not filename.endswith(f".{extension}"):
        raise NamingError(f"{label} 后缀须与 B006={media} 一致（.{extension}）: {filename!r}")
    return filename


def format_shot_time(shot_at: datetime) -> str:
    """拍摄时刻 → 文件名时间戳（Asia/Shanghai 本地时，yyyyMMddHHmmss，14 位）。"""
    if shot_at.tzinfo is None:
        raise NamingError("拍摄时间必须带时区（元数据统一 UTC 毫秒，文件名按 Asia/Shanghai 格式化）")
    return shot_at.astimezone(LOCAL_TZ).strftime(SHOT_TIME_FORMAT)


def build_media_filename(
    *,
    project_code: str,
    category_code: str,
    stage_code: str,
    node_code: str,
    capture_mode: CaptureMode,
    shot_at: datetime,
    media: MediaKind,
    tag: AttachTag | None = None,
) -> str:
    """影像文件名（photo/video）：六段公式＋可选附加标识。"""
    if media is MediaKind.PAPER:
        raise NamingError("纸质扫描件请使用 build_paper_filename")
    _require(PROJECT_CODE_PATTERN, project_code, "B001 项目编码")
    if category_code not in (*CATEGORY_CODES, "00"):
        raise NamingError(f"B002 危大类编码非法: {category_code!r}")
    _require(STAGE_CODE_PATTERN, stage_code, "B003 阶段编码")
    check_node_category_consistency(node_code, category_code)
    if capture_mode is CaptureMode.PHOTO_ONLY and media is not MediaKind.PHOTO:
        raise NamingError("P 类节点只允许照片介质（V/P 只决定媒体要求，后台手标为准）")
    ext = MEDIA_EXTENSIONS[media][0]
    name = "_".join(
        [
            check_filename_segment(project_code, "项目编码"),
            category_code,
            stage_code,
            check_filename_segment(node_code, "节点编号"),
            str(capture_mode),
            format_shot_time(shot_at),
        ]
    )
    if tag is not None:
        name += f"_{str(tag)}"
    return f"{name}.{ext}"


def build_paper_filename(
    *,
    project_code: str,
    category_code: str,
    stage_code: str,
    node_code: str,
    doc_no: str,
) -> str:
    """纸质单据扫描件文件名：``项目编码_危大类_阶段_节点编号_单据编号.pdf``。"""
    _require(PROJECT_CODE_PATTERN, project_code, "B001 项目编码")
    if category_code not in (*CATEGORY_CODES, "00"):
        raise NamingError(f"B002 危大类编码非法: {category_code!r}")
    _require(STAGE_CODE_PATTERN, stage_code, "B003 阶段编码")
    check_node_category_consistency(node_code, category_code)
    _require(DOC_NO_PATTERN, doc_no, "单据编号")
    name = "_".join(
        [
            check_filename_segment(project_code, "项目编码"),
            category_code,
            stage_code,
            check_filename_segment(node_code, "节点编号"),
            doc_no,
        ]
    )
    return f"{name}.{MEDIA_EXTENSIONS[MediaKind.PAPER][0]}"


def _date_dir(day: datetime) -> str:
    if day.tzinfo is None:
        raise NamingError("日目录日期必须带时区")
    return day.astimezone(LOCAL_TZ).strftime("%Y%m%d")


def _join_checked(*segments: str) -> PurePosixPath:
    """拼接相对路径并做 containment 校验：禁绝对路径、`..`、空段与分隔符注入。"""
    for segment in segments:
        if not segment or segment in {".", ".."} or "/" in segment or "\\" in segment:
            raise NamingError(f"路径段非法: {segment!r}")
    path = PurePosixPath(*segments)
    if path.is_absolute() or ".." in path.parts:
        raise NamingError(f"路径越界: {path}")
    return path


def build_media_relpath(
    *,
    project_code: str,
    category_code: str,
    stage_code: str,
    node_code: str,
    capture_mode: CaptureMode,
    shot_at: datetime,
    media: MediaKind,
    tag: AttachTag | None = None,
) -> PurePosixPath:
    """标准清单媒体对象键：``{项目}/{类别目录}/{阶段目录}/{YYYYMMDD}/{photo|video}/{文件名}``。"""
    filename = build_media_filename(
        project_code=project_code,
        category_code=category_code,
        stage_code=stage_code,
        node_code=node_code,
        capture_mode=capture_mode,
        shot_at=shot_at,
        media=media,
        tag=tag,
    )
    return _join_checked(
        check_filename_segment(project_code, "项目编码"),
        CATEGORY_DIRS[category_code],
        STAGE_DIRS[stage_code],
        _date_dir(shot_at),
        str(media),
        filename,
    )


def build_paper_relpath(
    *,
    project_code: str,
    category_code: str,
    stage_code: str,
    node_code: str,
    doc_no: str,
    day: datetime,
) -> PurePosixPath:
    """纸质单据对象键：``{项目}/{类别目录}/{阶段目录}/{YYYYMMDD}/paper/{文件名}``。"""
    filename = build_paper_filename(
        project_code=project_code, category_code=category_code, stage_code=stage_code, node_code=node_code, doc_no=doc_no
    )
    return _join_checked(
        check_filename_segment(project_code, "项目编码"),
        CATEGORY_DIRS[category_code],
        STAGE_DIRS[stage_code],
        _date_dir(day),
        str(MediaKind.PAPER),
        filename,
    )


def build_nonlist_relpath(
    *,
    project_code: str,
    scene: NonListScene,
    stage_code: str,
    shot_at: datetime,
    media: MediaKind,
    tag: AttachTag | None = None,
    doc_no: str | None = None,
) -> PurePosixPath:
    """非清单媒体对象键：``{项目}/00_非清单影像/{三类子目录}/{YYYYMMDD}/{photo|video|paper}/{文件名}``。

    与标准清单目录的差异：以"三类子目录"替代"阶段目录"层级；B003 阶段编码仍在文件名中表达。
    非清单媒体不计入 215 节点采集完整度分母（D-3）。
    """
    if scene not in NON_LIST_SCENES_SET:
        raise NamingError(f"非清单子目录仅限三类固定场景: {scene!r}")
    if media is MediaKind.PAPER:
        if not doc_no:
            raise NamingError("非清单纸质扫描件必须提供单据编号")
        filename = build_paper_filename(
            project_code=project_code, category_code="00", stage_code=stage_code, node_code=T00_NODE_CODE, doc_no=doc_no
        )
    else:
        filename = build_media_filename(
            project_code=project_code,
            category_code="00",
            stage_code=stage_code,
            node_code=T00_NODE_CODE,
            capture_mode=CaptureMode.VIDEO_PLUS_PHOTO if media is MediaKind.VIDEO else CaptureMode.PHOTO_ONLY,
            shot_at=shot_at,
            media=media,
            tag=tag,
        )
    return _join_checked(
        check_filename_segment(project_code, "项目编码"),
        NON_LIST_DIR,
        str(scene),
        _date_dir(shot_at),
        str(media),
        filename,
    )
