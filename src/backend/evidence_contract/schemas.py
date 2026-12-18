"""媒体证据元数据 pydantic 契约（ADR-002 D-4 / DEC-005）：B001~B304 的可执行校验模型。

Bxxx 字段别名集合与 `fields.FIELD_DICTIONARY` 同源，测试强制两者一一对应；
额外运行态上下文标志（attach_tag / is_accident / nonlist_scene / min_duty_role）无 B 别名，
用于支撑留存计算 `compute_retention()` 与 P 类险情视频放行/B304 一致性核验。
"""

import re
import uuid as uuid_lib
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from evidence_contract.dictionaries import (
    CATEGORY_DIRS,
    NON_LIST_CATEGORY_CODE,
    NON_LIST_DIR,
    NON_LIST_SCENES,
    SPECIAL_SCENE_TAGS,
    STAGE_CODES,
    STAGE_DIRS,
    AttachTag,
    CaptureMode,
    DutyRole,
    MediaKind,
    NonListScene,
)
from evidence_contract.naming import (
    ANY_NODE_CODE_PATTERN,
    DOC_NO_PATTERN,
    LOCAL_TZ,
    PROJECT_CODE_PATTERN,
    SHOT_TIME_SEGMENT_PATTERN,
    NamingError,
    check_date_dir,
    check_media_filename,
    check_node_category_consistency,
    format_shot_time,
)
from evidence_contract.retention import RetentionDecision, resolve_retention

_GPS_PATTERN = re.compile(r"^(-?\d{1,2}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_NON_LIST_SCENE_NAMES = frozenset(str(scene) for scene in NON_LIST_SCENES)
_SEQ_SUFFIX_PATTERN = re.compile(r"-\d{2,4}$")


def _normalize_utc_ms(value: datetime, label: str) -> datetime:
    """D-4/DEC-005 时间精度铁律：要求带时区并统一归一为 UTC 毫秒精度，兼容 datetime.now(UTC)。"""
    if value.tzinfo is None:
        raise ValueError(f"{label} 必须带时区（统一 UTC 毫秒）")
    utc_val = value.astimezone(UTC)
    return utc_val.replace(microsecond=(utc_val.microsecond // 1000) * 1000)


class MediaEvidenceMeta(BaseModel):
    """单条媒体证据的标准化元数据（24 字段契约＋留存/场景标志的可执行形态）。"""

    model_config = ConfigDict(populate_by_name=True)

    # ── B001~B011 必填核心 ────────────────────────────────────────────
    project_code: str = Field(alias="B001", description="全国通用唯一项目编码（如 PRJ-2026-A1B2C3D4）")
    category_code: str = Field(alias="B002", description="危大类编码 01~11/00")
    stage_code: str = Field(alias="B003", description="施工阶段编码 01/02/03")
    node_code: str = Field(alias="B004", description="采集节点编号 A-册-序 / A-册-E序 / T-00")
    capture_mode: CaptureMode = Field(alias="B005", description="采集形态 V/P（后台手标，不推导）")
    media_kind: MediaKind = Field(alias="B006", description="介质类型 photo/video/paper")
    shot_at: datetime = Field(alias="B007", description="拍摄时间（UTC 毫秒，采集端声明）")
    shooter_emp_no: str = Field(alias="B008", min_length=1, max_length=32, description="拍摄人员工号")
    related_doc_nos: str = Field(alias="B009", max_length=512, description="关联纸质单据编号，英文逗号分隔，可空串")
    core_risk_brief: str = Field(alias="B010", min_length=1, max_length=256, description="核心风险简述 ≤256 字")
    media_guid: uuid_lib.UUID = Field(alias="B011", description="影像全局 GUID")

    # ── B101~B106 业务选填 ────────────────────────────────────────────
    gps: str | None = Field(default=None, alias="B101", description="GPS 坐标 lat,lon（WGS84）")
    bim_component_code: str | None = Field(default=None, alias="B102", max_length=64)
    site_location_desc: str | None = Field(default=None, alias="B103", max_length=128)
    supplement_note: str | None = Field(default=None, alias="B104", max_length=50, description="影像补充说明 ≤50 字")
    rectify_flag: Literal["QZ", "GZ", "HW"] | None = Field(default=None, alias="B105", description="整改闭环标识，无/空=None")
    supervision_inspect_no: str | None = Field(default=None, alias="B106", max_length=64)

    # ── B201~B203 AI 预留（一期可空不实现）────────────────────────────
    ai_risk_labels: str | None = Field(default=None, alias="B201", max_length=255)
    ai_confidence: float | None = Field(default=None, alias="B202", ge=0.0, le=1.0)
    ai_snapshot_ref: str | None = Field(default=None, alias="B203", max_length=64)

    # ── B301~B304 系统存证 ────────────────────────────────────────────
    sha256: str = Field(alias="B301", description="原始文件 SHA256（64 位小写十六进制）")
    attested_at: datetime = Field(alias="B302", description="平台存证时间戳（UTC 毫秒，服务端固化）")
    uploader_emp_no: str = Field(alias="B303", min_length=1, max_length=32, description="上传操作人工号")
    storage_path: str = Field(alias="B304", min_length=1, max_length=512, description="原始文件逻辑归档路径（不直接作为云端物理对象键）")

    # ── DEC-005 留存与场景判定辅助标志（无 B 别名）───────────────────
    attach_tag: AttachTag | None = Field(default=None, exclude=True, description="文件名附加标识(QZ/GZ/HW/LZ/YJ/JC)")
    is_accident: bool = Field(default=False, exclude=True, description="是否事故调查取证")
    nonlist_scene: NonListScene | None = Field(default=None, exclude=True, description="00非清单场景")
    min_duty_role: DutyRole | None = Field(default=None, exclude=True, description="节点最低履职角色(SA/SP/SZ)")

    @field_validator("project_code")
    @classmethod
    def _v_project_code(cls, value: str) -> str:
        if not PROJECT_CODE_PATTERN.match(value):
            raise ValueError(f"B001 项目编码须为 3-32 位大写字母/数字/连字符: {value!r}")
        return value

    @field_validator("category_code")
    @classmethod
    def _v_category_code(cls, value: str) -> str:
        if value != NON_LIST_CATEGORY_CODE and value not in CATEGORY_DIRS:
            raise ValueError(f"B002 危大类编码仅允许 01~11/00: {value!r}")
        return value

    @field_validator("stage_code")
    @classmethod
    def _v_stage_code(cls, value: str) -> str:
        if value not in STAGE_CODES:
            raise ValueError(f"B003 施工阶段编码仅允许 01/02/03: {value!r}")
        return value

    @field_validator("node_code")
    @classmethod
    def _v_node_code(cls, value: str) -> str:
        if not ANY_NODE_CODE_PATTERN.match(value):
            raise ValueError(f"B004 节点编号须为 A-册-序 / A-册-E序 / T-00: {value!r}")
        return value

    @field_validator("shot_at", "attested_at")
    @classmethod
    def _v_ms(cls, value: datetime) -> datetime:
        return _normalize_utc_ms(value, "时间字段")

    @field_validator("related_doc_nos")
    @classmethod
    def _v_doc_nos(cls, value: str) -> str:
        if value == "":
            return value
        for doc_no in value.split(","):
            if ".." in doc_no or doc_no.endswith(".") or not DOC_NO_PATTERN.match(doc_no):
                raise ValueError(f"B009 单据编号段非法（英文逗号分隔，允许字母/数字/-/.）: {doc_no!r}")
        return value

    @field_validator("gps")
    @classmethod
    def _v_gps(cls, value: str | None) -> str | None:
        if value is None:
            return value
        match = _GPS_PATTERN.match(value)
        if not match:
            raise ValueError(f"B101 GPS 坐标格式须为 lat,lon: {value!r}")
        lat, lon = float(match.group(1)), float(match.group(2))
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise ValueError(f"B101 GPS 坐标超出经纬度范围: {value!r}")
        return value

    @field_validator("rectify_flag", mode="before")
    @classmethod
    def _v_rectify_flag(cls, value: object) -> object:
        if value in (None, "", "无"):
            return None
        return value

    @field_validator("sha256")
    @classmethod
    def _v_sha256(cls, value: str) -> str:
        if not _SHA256_PATTERN.match(value):
            raise ValueError("B301 须为 64 位小写十六进制 SHA256")
        return value

    def _extract_filename_tag(self) -> AttachTag | None:
        filename = self.storage_path.rsplit("/", 1)[-1]
        stem = filename.rsplit(".", 1)[0]
        parts = stem.split("_")
        if self.media_kind in (MediaKind.PHOTO, MediaKind.VIDEO) and len(parts) == 7:
            return AttachTag(parts[6])
        return None

    def effective_tags(self) -> frozenset[AttachTag]:
        """汇总显式附加标识、B105 整改标识与文件名附加标识，供留存引擎与特殊视频判定共用。"""
        tags: set[AttachTag] = set()
        if self.attach_tag is not None:
            tags.add(self.attach_tag)
        if self.rectify_flag is not None:
            tags.add(AttachTag(self.rectify_flag))
        try:
            file_tag = self._extract_filename_tag()
        except ValueError:
            file_tag = None
        if file_tag is not None:
            tags.add(file_tag)
        return frozenset(tags)

    def compute_retention(self) -> RetentionDecision:
        """基于元数据字段直接实算对象级留存档位（与 B6 矩阵零漂移）。"""
        return resolve_retention(
            capture_mode=self.capture_mode,
            stage_code=self.stage_code,
            tags=self.effective_tags(),
            accident_forensic=self.is_accident or self.nonlist_scene is NonListScene.ACCIDENT_FORENSIC,
            category_code=self.category_code,
            nonlist_scene=self.nonlist_scene,
        )

    @model_validator(mode="after")
    def _v_cross_field(self) -> "MediaEvidenceMeta":
        # 1. B002↔B004 同构：T-00 只能配 00；A-册-序/A-册-E序 册号必须映射所属类别
        check_node_category_consistency(self.node_code, self.category_code)

        # 2. B304 逻辑归档路径防注入、六段拓扑与元数据逐段一致性
        path = self.storage_path
        segments = path.split("/")
        if path.startswith("/") or "\\" in path or any(seg in {"", ".", ".."} for seg in segments):
            raise ValueError(f"B304 存储路径非法（绝对路径/越界/空段）: {path!r}")
        if len(segments) != 6:
            raise ValueError(f"B304 存储路径须为 6 段（项目/目录/子目录/日期/介质/文件名）: {path!r}")
        if segments[0] != self.project_code:
            raise ValueError(f"B304 首段须为 B001 项目编码: {path!r}")
        if self.category_code == NON_LIST_CATEGORY_CODE:
            if segments[1] != NON_LIST_DIR:
                raise ValueError(f"B002=00 的 B304 次段须为 {NON_LIST_DIR}: {path!r}")
            if segments[2] not in _NON_LIST_SCENE_NAMES:
                raise ValueError(f"B002=00 的 B304 第三段须为三类非清单场景之一: {path!r}")
            if self.nonlist_scene is not None and segments[2] != str(self.nonlist_scene):
                raise ValueError(f"B304 第三段非清单场景与 nonlist_scene 不一致: {path!r}")
        else:
            if self.nonlist_scene is not None:
                raise ValueError("非 00 类清单影像不得填写 nonlist_scene")
            if segments[1] != CATEGORY_DIRS[self.category_code]:
                raise ValueError(f"B304 次段须为类别目录 {CATEGORY_DIRS[self.category_code]}: {path!r}")
            if segments[2] != STAGE_DIRS[self.stage_code]:
                raise ValueError(f"B304 第三段须为阶段目录 {STAGE_DIRS[self.stage_code]}: {path!r}")

        expected_day_dir = self.shot_at.astimezone(LOCAL_TZ).strftime("%Y%m%d")
        try:
            date_dir = check_date_dir(segments[3], "B304 日期目录")
            if date_dir != expected_day_dir:
                raise ValueError(f"B304 第四段日期目录({date_dir})与 B007 本地日期({expected_day_dir})不一致")
            if segments[4] != str(self.media_kind):
                raise ValueError(f"B304 第五段须为介质目录 {self.media_kind}: {path!r}")
            filename = check_media_filename(segments[5], self.media_kind, "B304 文件名")
        except NamingError as exc:
            raise ValueError(str(exc)) from exc

        # 3. B304 末段文件名内部各段与元数据一致性校验
        stem = filename.rsplit(".", 1)[0]
        parts = stem.split("_")
        file_tag: AttachTag | None = None
        if self.media_kind in (MediaKind.PHOTO, MediaKind.VIDEO):
            if len(parts) not in (6, 7):
                raise ValueError(f"B304 影像文件名段数不合法: {filename!r}")
            fn_proj, fn_cat, fn_stage, fn_node, fn_mode, fn_time = parts[:6]
            if (fn_proj, fn_cat, fn_stage, fn_node, fn_mode) != (
                self.project_code,
                self.category_code,
                self.stage_code,
                self.node_code,
                str(self.capture_mode),
            ):
                raise ValueError(f"B304 文件名头字段与 B001~B005 元数据不一致: {filename!r}")
            if not SHOT_TIME_SEGMENT_PATTERN.match(fn_time):
                raise ValueError(f"B304 文件名时间戳段须为 17 位毫秒(yyyyMMddHHmmssSSS)加可选序号: {filename!r}")
            expected_shot_ts = format_shot_time(self.shot_at)
            if fn_time[:17] != expected_shot_ts:
                raise ValueError(
                    f"B304 文件名时间戳({fn_time[:17]})与 B007 本地毫秒时间({expected_shot_ts})不一致: {filename!r}"
                )
            if fn_time[:8] != date_dir:
                raise ValueError(f"B304 文件名日期与目录日期不一致: {filename!r}")
            if len(parts) == 7:
                try:
                    file_tag = AttachTag(parts[6])
                except ValueError as exc:
                    raise ValueError(f"B304 文件名附加标识非法: {parts[6]!r}") from exc
        else:
            if len(parts) != 5:
                raise ValueError(f"B304 纸质单据文件名段数不合法: {filename!r}")
            fn_proj, fn_cat, fn_stage, fn_node, fn_doc = parts
            if (fn_proj, fn_cat, fn_stage, fn_node) != (
                self.project_code,
                self.category_code,
                self.stage_code,
                self.node_code,
            ):
                raise ValueError(f"B304 纸质单据文件名头字段与 B001~B004 元数据不一致: {filename!r}")
            base_doc = _SEQ_SUFFIX_PATTERN.sub("", fn_doc)
            if ".." in base_doc or not DOC_NO_PATTERN.match(base_doc):
                raise ValueError(f"B304 纸质单据文件名单据编号段非法: {filename!r}")

        if self.media_kind in (MediaKind.PHOTO, MediaKind.VIDEO):
            if self.attach_tag is not None and file_tag is not self.attach_tag:
                raise ValueError(f"B304 文件名标识({file_tag})与 attach_tag({self.attach_tag})不一致")
            if self.rectify_flag is not None and file_tag is not AttachTag(self.rectify_flag):
                raise ValueError(f"B304 文件名标识({file_tag})与 B105({self.rectify_flag})不一致")

        # 4. DEC-005：常规 P 类节点仅限照片；标记隐患/险情/应急/事故或 00 非清单场景允许视频(.MP4)
        tags = self.effective_tags()
        if self.capture_mode is CaptureMode.PHOTO_ONLY and self.media_kind is MediaKind.VIDEO:
            has_special_video_unlock = (
                bool(tags & SPECIAL_SCENE_TAGS)
                or self.is_accident
                or self.category_code == NON_LIST_CATEGORY_CODE
            )
            if not has_special_video_unlock:
                raise ValueError("常规 P 类节点不允许视频介质；仅隐患/险情/应急/事故场景可上传 .MP4")

        return self
