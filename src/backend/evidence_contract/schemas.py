"""媒体证据元数据 pydantic 契约（ADR-002 D-4）：B001~B304 的可执行校验模型。

字段别名即 B 编码（与 `fields.FIELD_DICTIONARY` 同源，测试强制两者一一对应）。
采集端/服务端提交元数据时以本模型校验；AI 预留字段（B201~B203）一期可空不实现。
"""

import re
import uuid as uuid_lib
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from evidence_contract.dictionaries import (
    CATEGORY_DIRS,
    NON_LIST_DIR,
    NON_LIST_SCENES,
    STAGE_CODES,
    STAGE_DIRS,
    AttachTag,
    CaptureMode,
    MediaKind,
)
from evidence_contract.naming import (
    ANY_NODE_CODE_PATTERN,
    DOC_NO_PATTERN,
    PROJECT_CODE_PATTERN,
    NamingError,
    check_date_dir,
    check_media_filename,
    check_node_category_consistency,
)

_GPS_PATTERN = re.compile(r"^(-?\d{1,2}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_NON_LIST_SCENE_NAMES = frozenset(str(scene) for scene in NON_LIST_SCENES)


def _check_ms_precision(value: datetime, label: str) -> datetime:
    """D-4 时间精度铁律：UTC 毫秒级；微秒必须是毫秒的整数倍，拒绝秒级/微秒级混入。"""
    if value.tzinfo is None:
        raise ValueError(f"{label} 必须带时区（统一 UTC 毫秒）")
    if value.microsecond % 1000 != 0:
        raise ValueError(f"{label} 必须为毫秒精度（微秒部分须为 1000 的整数倍）")
    return value


class MediaEvidenceMeta(BaseModel):
    """单条媒体证据的标准化元数据（24 字段契约的可执行形态）。"""

    model_config = ConfigDict(populate_by_name=True)

    # ── B001~B011 必填核心 ────────────────────────────────────────────
    project_code: str = Field(alias="B001", description="项目唯一编码 TJ-YYYY-NNNN")
    category_code: str = Field(alias="B002", description="危大类编码 01~11/00")
    stage_code: str = Field(alias="B003", description="施工阶段编码 01/02/03")
    node_code: str = Field(alias="B004", description="采集节点编号 A-册-序 / A-册-E序 / T-00")
    capture_mode: CaptureMode = Field(alias="B005", description="采集形态 V/P（后台手标，不推导）")
    media_kind: MediaKind = Field(alias="B006", description="介质类型 photo/video/paper")
    shot_at: datetime = Field(alias="B007", description="拍摄时间（UTC 毫秒，采集端声明）")
    shooter_emp_no: str = Field(alias="B008", min_length=1, max_length=32, description="拍摄人员工号")
    related_doc_nos: str = Field(alias="B009", max_length=512, description="关联纸质单据编号，英文逗号分隔，可空串")
    core_risk_brief: str = Field(alias="B010", min_length=1, max_length=20, description="核心风险简述 ≤20 字")
    media_guid: uuid_lib.UUID = Field(alias="B011", description="影像全局 GUID")

    # ── B101~B106 业务选填 ────────────────────────────────────────────
    gps: str | None = Field(default=None, alias="B101", description="GPS 坐标 lat,lon（WGS84）")
    bim_component_code: str | None = Field(default=None, alias="B102", max_length=64)
    site_location_desc: str | None = Field(default=None, alias="B103", max_length=128)
    supplement_note: str | None = Field(default=None, alias="B104", max_length=50, description="影像补充说明 ≤50 字")
    rectify_flag: Literal["QZ", "GZ", "HW"] | None = Field(default=None, alias="B105", description="整改闭环标识，无=空")
    supervision_inspect_no: str | None = Field(default=None, alias="B106", max_length=64)

    # ── B201~B203 AI 预留（一期可空不实现）────────────────────────────
    ai_risk_labels: str | None = Field(default=None, alias="B201", max_length=255)
    ai_confidence: float | None = Field(default=None, alias="B202", ge=0.0, le=1.0)
    ai_snapshot_ref: str | None = Field(default=None, alias="B203", max_length=64)

    # ── B301~B304 系统存证 ────────────────────────────────────────────
    sha256: str = Field(alias="B301", description="原始文件 SHA256（64 位小写十六进制）")
    attested_at: datetime = Field(alias="B302", description="平台存证时间戳（UTC 毫秒，服务端固化）")
    uploader_emp_no: str = Field(alias="B303", min_length=1, max_length=32, description="上传操作人工号")
    storage_path: str = Field(alias="B304", min_length=1, max_length=512, description="原始文件存储路径（对象键）")

    @field_validator("project_code")
    @classmethod
    def _v_project_code(cls, value: str) -> str:
        if not PROJECT_CODE_PATTERN.match(value):
            raise ValueError(f"B001 项目编码须为 TJ-YYYY-NNNN: {value!r}")
        return value

    @field_validator("category_code")
    @classmethod
    def _v_category_code(cls, value: str) -> str:
        if value != "00" and value not in CATEGORY_DIRS:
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
        return _check_ms_precision(value, "时间字段")

    @field_validator("related_doc_nos")
    @classmethod
    def _v_doc_nos(cls, value: str) -> str:
        if value == "":
            return value
        for doc_no in value.split(","):
            if not DOC_NO_PATTERN.match(doc_no):
                raise ValueError(f"B009 单据编号段非法（英文逗号分隔）: {doc_no!r}")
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

    @field_validator("sha256")
    @classmethod
    def _v_sha256(cls, value: str) -> str:
        if not _SHA256_PATTERN.match(value):
            raise ValueError("B301 须为 64 位小写十六进制 SHA256")
        return value

    @model_validator(mode="after")
    def _v_cross_field(self) -> "MediaEvidenceMeta":
        # B002↔B004 同构：T-00 只能配 00；A-册-序/A-册-E序 册号必须映射所属类别
        check_node_category_consistency(self.node_code, self.category_code)
        # P 类节点只允许照片介质（V/P 只决定媒体要求）
        if self.capture_mode is CaptureMode.PHOTO_ONLY and self.media_kind is MediaKind.VIDEO:
            raise ValueError("P 类节点不允许视频介质")
        # B105 整改闭环标识与附加标识同词（QZ/GZ/HW 属 AttachTag 子集）
        if self.rectify_flag is not None and self.rectify_flag not in {str(tag) for tag in AttachTag}:
            raise ValueError(f"B105 非法: {self.rectify_flag!r}")
        # B304 对象键防注入＋双 00 同构：相对路径、禁越界、首段=B001、次段与 B002 一致
        path = self.storage_path
        segments = path.split("/")
        if path.startswith("/") or "\\" in path or any(seg in {"", ".", ".."} for seg in segments):
            raise ValueError(f"B304 存储路径非法（绝对路径/越界/空段）: {path!r}")
        if len(segments) != 6:
            raise ValueError(f"B304 存储路径须为 6 段（项目/目录/子目录/日期/介质/文件名）: {path!r}")
        if segments[0] != self.project_code:
            raise ValueError(f"B304 首段须为 B001 项目编码: {path!r}")
        if self.category_code == "00":
            if segments[1] != NON_LIST_DIR:
                raise ValueError(f"B002=00 的 B304 次段须为 {NON_LIST_DIR}: {path!r}")
            if segments[2] not in _NON_LIST_SCENE_NAMES:
                raise ValueError(f"B002=00 的 B304 第三段须为三类非清单场景之一: {path!r}")
        else:
            if segments[1] != CATEGORY_DIRS[self.category_code]:
                raise ValueError(f"B304 次段须为类别目录 {CATEGORY_DIRS[self.category_code]}: {path!r}")
            if segments[2] != STAGE_DIRS[self.stage_code]:
                raise ValueError(f"B304 第三段须为阶段目录 {STAGE_DIRS[self.stage_code]}: {path!r}")
        try:
            check_date_dir(segments[3], "B304 日期目录")
            check_media_filename(segments[5], self.media_kind, "B304 文件名")
        except NamingError as exc:
            raise ValueError(str(exc)) from exc
        if segments[4] != str(self.media_kind):
            raise ValueError(f"B304 第五段须为介质目录 {self.media_kind}: {path!r}")
        return self
