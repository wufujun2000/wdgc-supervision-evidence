"""租户扩展节点与项目基线锁定 schema（ADR-002 D-1/D-6）。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.platform.node_library.schema import StandardNodeOutSchema
from evidence_contract import STAGE_CODES, CaptureMode, DutyRole, is_valid_ext_node_code, node_code_volume

# 保留导入供基线装配/对比复用
_ = StandardNodeOutSchema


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


class TenantNodeExtApiCreateSchema(TenantNodeExtCreateSchema):
    """租户扩展节点 REST 创建入参（须显式绑定对照的已发布平台基线版本ID）。"""

    base_version_id: int = Field(..., ge=1, description="对照的已发布平台基线版本ID")


class TenantNodeExtDutyRoleUpdateSchema(BaseModel):
    """租户扩展节点最低履职角色手标更新入参。"""

    min_duty_role: DutyRole | None = Field(default=None, description="最低履职角色 SA/SP/SZ，传 null 清空")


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


class BaselineLockDetailOutSchema(BaselineLockOutSchema):
    """项目基线版本锁定详情（含版本编码与名称）。"""

    baseline_version_code: str
    baseline_version_name: str


class ProjectBaselineLockSummaryOutSchema(BaseModel):
    """项目基线锁定状态与换锁历史摘要。"""

    project_id: int
    active: BaselineLockDetailOutSchema | None = None
    history: list[BaselineLockDetailOutSchema] = Field(default_factory=list)
    existing_node_count: int = 0


class ProjectBaselineRelockSchema(BaseModel):
    """在监/筹备中项目切换锁定平台标准节点基线版本入参（DEC-005 §五）。"""

    baseline_version_id: int = Field(..., ge=1, description="目标已发布平台基线版本ID")
    expected_lock_version: int | None = Field(None, ge=0, description="当前乐观锁版本号（可选）")
    reason: str = Field(..., min_length=2, max_length=200, description="换锁原因（必填，写入审计）")

    @field_validator("reason")
    @classmethod
    def _v_reason(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("换锁原因至少需 2 个有效字符")
        return stripped


class ProjectBaselineRelockOutSchema(BaseModel):
    """项目基线换锁结果（仅作用于换锁后新选加节点，不改写既有项目节点快照）。"""

    lock: BaselineLockDetailOutSchema
    previous_baseline_version_id: int | None = None
    changed: bool
    existing_node_count: int
    note: str


class BaselineNodeDiffItemSchema(BaseModel):
    """基线版本差异节点条目。"""

    node_code: str
    category_code: str
    stage_code: str
    capture_mode: str
    min_duty_role: str | None = None
    process_name: str
    changed_fields: list[str] = Field(default_factory=list)
    previous_min_duty_role: str | None = None
    previous_capture_mode: str | None = None
    previous_process_name: str | None = None


class ProjectBaselineDiffOutSchema(BaseModel):
    """项目当前锁定版本与目标已发布版本差异比对结果。"""

    project_id: int
    current_version_id: int | None = None
    current_version_code: str | None = None
    target_version_id: int
    target_version_code: str
    added_nodes: list[BaselineNodeDiffItemSchema] = Field(default_factory=list)
    removed_nodes: list[BaselineNodeDiffItemSchema] = Field(default_factory=list)
    changed_nodes: list[BaselineNodeDiffItemSchema] = Field(default_factory=list)
    existing_node_count: int = 0
    affected_existing_node_codes: list[str] = Field(default_factory=list)


class ProjectSelectableNodeItemSchema(BaseModel):
    """项目级节点选加目录条目（T-0036 DoD #7，standard_node_id 与 tenant_node_ext_id 严格互斥）。"""

    node_source: Literal["baseline", "ext"]
    standard_node_id: int | None = None
    tenant_node_ext_id: int | None = None
    node_code: str
    category_code: str
    stage_code: str
    capture_mode: str
    min_duty_role: str | None = None
    process_name: str
    risk_desc: str | None = None
    sub_table_group: str | None = None
    selectable: bool


class ProjectSelectableNodeCatalogOutSchema(BaseModel):
    """项目级「锁定标准节点 ∪ 本企已启用扩展节点」选加目录响应。"""

    project_id: int
    baseline_version_id: int
    baseline_version_code: str
    actor_role: str
    items: list[ProjectSelectableNodeItemSchema] = Field(default_factory=list)
