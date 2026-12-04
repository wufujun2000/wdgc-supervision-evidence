"""租户扩展节点与项目基线锁定 schema（ADR-002 D-1/D-6）。"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.platform.node_library.schema import StandardNodeOutSchema
from evidence_contract import STAGE_CODES, CaptureMode, DutyRole, is_valid_ext_node_code, node_code_volume


class TenantNodeExtCreateSchema(BaseModel):
    """租户扩展节点创建入参：编号 A-册-E序；册号/类别由服务端按编号派生，不接受入参指定。"""

    node_code: str = Field(description="扩展节点编号 A-册-E序（如 A-4-E1）")
    stage_code: str = Field(min_length=2, max_length=2, description="施工阶段编码 01/02/03")
    capture_mode: CaptureMode = Field(description="采集形态 V/P（租户手标，平台不审核不推导）")
    min_duty_role: DutyRole | None = Field(default=None, description="最低履职角色 SA/SP/SZ（租户手标，系统不推导）")
    process_name: str = Field(min_length=1, max_length=255, description="工序/节点名称")
    risk_desc: str | None = None
    supervision_duty: str | None = None
    capture_timing: str | None = Field(default=None, max_length=512)
    capture_content: str | None = None
    related_documents: str | None = Field(default=None, max_length=512)

    @field_validator("node_code")
    @classmethod
    def _v_node_code(cls, value: str) -> str:
        if not is_valid_ext_node_code(value):
            raise ValueError(f"扩展节点编号须为 A-册-E序（册1~11、E序1~999、无前导零）: {value!r}")
        return value

    @field_validator("stage_code")
    @classmethod
    def _v_stage_code(cls, value: str) -> str:
        if value not in STAGE_CODES:
            raise ValueError(f"阶段编码仅允许 01/02/03: {value!r}")
        return value

    @property
    def volume(self) -> int:
        return node_code_volume(self.node_code)


class TenantNodeExtOutSchema(BaseModel):
    """租户扩展节点出参。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    node_code: str
    volume: int
    category_code: str
    stage_code: str
    capture_mode: str
    min_duty_role: str | None = None
    process_name: str
    base_version_id: int
    status: int


class BaselineLockOutSchema(BaseModel):
    """项目基线版本锁定出参。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    baseline_version_id: int
    lock_version: int
    status: int
    locked_time: datetime
    replaced_time: datetime | None


class AssembledNodeLibrarySchema(BaseModel):
    """采集装配结果：项目锁定版本的标准节点 ∪ 本租户启用扩展（D-6 方案甲装配规则）。"""

    project_id: int
    baseline_version_id: int
    baseline_version_code: str
    standard_nodes: list[StandardNodeOutSchema]
    extension_nodes: list[TenantNodeExtOutSchema]
