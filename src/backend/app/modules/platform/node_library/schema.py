"""平台标准节点库 schema（ADR-002 D-1/D-6）：版本与节点行的入出参契约。"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from evidence_contract import CATEGORY_BY_VOLUME, STAGE_CODES, CaptureMode, DutyRole, is_valid_node_code


class BaselineVersionCreateSchema(BaseModel):
    """创建基线版本（草稿）入参。"""

    version_code: str = Field(min_length=1, max_length=32, description="版本编码，如 2026-11-30-v1")
    name: str = Field(min_length=1, max_length=128, description="版本名称")
    source_basis: str | None = Field(default=None, max_length=255, description="来源依据（源文/决议）")
    remark: str | None = Field(default=None, description="备注")


class StandardNodeRowSchema(BaseModel):
    """标准节点行（导入/录入共用）：编号、册号↔类别同构与枚举值在此强制校验。"""

    node_code: str = Field(description="节点编号 A-册-序")
    volume: int = Field(ge=1, le=11, description="册号 1~11")
    seq: int = Field(ge=1, le=999, description="全册连续序号")
    category_code: str = Field(min_length=2, max_length=2, description="危大类编码 01~11")
    stage_code: str = Field(min_length=2, max_length=2, description="施工阶段编码 01/02/03")
    capture_mode: CaptureMode = Field(description="采集形态 V/P（后台手标）")
    min_duty_role: DutyRole | None = Field(default=None, description="最低履职角色 SA/SP/SZ（后台手标，可空）")
    process_name: str = Field(min_length=1, max_length=255, description="工序/节点名称")
    risk_desc: str | None = None
    supervision_duty: str | None = None
    capture_timing: str | None = Field(default=None, max_length=512)
    capture_content: str | None = None
    related_documents: str | None = Field(default=None, max_length=512)
    sub_table_group: str | None = Field(default=None, max_length=64)
    sub_table: str | None = Field(default=None, max_length=64)

    @field_validator("node_code")
    @classmethod
    def _v_node_code(cls, value: str) -> str:
        if not is_valid_node_code(value):
            raise ValueError(f"节点编号须为 A-册-序（册1~11、序1~999、无前导零）: {value!r}")
        return value

    @field_validator("stage_code")
    @classmethod
    def _v_stage_code(cls, value: str) -> str:
        if value not in STAGE_CODES:
            raise ValueError(f"阶段编码仅允许 01/02/03: {value!r}")
        return value

    @field_validator("capture_mode", mode="before")
    @classmethod
    def _v_capture_mode(cls, value: object) -> object:
        if value not in (CaptureMode.VIDEO_PLUS_PHOTO, CaptureMode.PHOTO_ONLY, "V", "P"):
            raise ValueError(f"采集形态仅允许 V/P: {value!r}")
        return value

    def model_post_init(self, __context: object, /) -> None:
        # 同构校验：编号册号 ↔ 册号字段 ↔ 类别码（A-4-11 必属 04 脚手架）
        parts = self.node_code.split("-")
        if int(parts[1]) != self.volume or int(parts[2]) != self.seq:
            raise ValueError(f"节点编号 {self.node_code} 与册号/序号字段不一致")
        if str(CATEGORY_BY_VOLUME[self.volume]) != self.category_code:
            raise ValueError(f"册号 {self.volume} 对应危大类 {CATEGORY_BY_VOLUME[self.volume]}，收到 {self.category_code!r}")


class BaselineVersionOutSchema(BaseModel):
    """基线版本出参。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    version_code: str
    name: str
    status: int
    source_basis: str | None
    node_count: int
    v_count: int
    p_count: int
    published_time: datetime | None
    remark: str | None = None
    current_node_count: int = 0
    labeled_count: int = 0
    unlabeled_count: int = 0


class BaselineVersionCloneSchema(BaseModel):
    """复制已发布基线版本生成新草稿入参（DEC-005 §五）。"""

    version_code: str = Field(min_length=1, max_length=32, description="新草稿版本编码")
    name: str = Field(min_length=1, max_length=128, description="新草稿版本名称")
    source_basis: str | None = Field(default=None, max_length=255, description="来源依据（留空则沿用源版本）")
    remark: str | None = Field(default=None, description="备注")


class NodeDutyRoleUpdateSchema(BaseModel):
    """单条标准节点最低履职角色标注入参。"""

    min_duty_role: DutyRole | None = Field(default=None, description="最低履职角色 SA/SP/SZ，传 null 清空")


class BatchUpdateDutyRoleSchema(BaseModel):
    """多选批量设置标准节点最低履职角色入参（DEC-005 §五）。"""

    node_codes: list[str] = Field(min_length=1, max_length=500, description="待标注的标准节点编号列表")
    min_duty_role: DutyRole | None = Field(default=None, description="最低履职角色 SA/SP/SZ，传 null 清空")


class BatchUpdateDutyRoleOutSchema(BaseModel):
    """批量设置最低履职角色出参。"""

    version_id: int
    updated_count: int
    min_duty_role: str | None
    node_codes: list[str]


class StandardNodeOutSchema(BaseModel):
    """标准节点出参。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    version_id: int
    node_code: str
    volume: int
    seq: int
    category_code: str
    stage_code: str
    capture_mode: str
    min_duty_role: str | None = None
    process_name: str
    risk_desc: str | None = None
    supervision_duty: str | None = None
    capture_timing: str | None = None
    status: int
