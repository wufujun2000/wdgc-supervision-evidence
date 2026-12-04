"""平台标准节点库模型（方案甲平台侧：版本化基线快照，ADR-002 D-1/D-6）。

- plat_node_baseline_version：全局标准基线的不可变版本快照头（草稿→发布→归档）；
- plat_standard_node：某一版本下的标准节点行，业务身份为 ``A-册-序``（D-1），
  废弃旧 node_uid/legacy/subcategory 体系；V/P 为后台手标值，系统只存储不推导。
表空间纪律：plat_* 平台域表无 tenant_id（基线对租户只读）。
"""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import ModelMixin


class PlatNodeBaselineVersionModel(ModelMixin):
    """平台标准节点基线版本头（发布后冻结，升级＝新建版本，严禁静默改写历史）。"""

    __tablename__: str = "plat_node_baseline_version"
    __table_args__: dict[str, str] = {"comment": "平台标准节点基线版本表"}

    version_code: Mapped[str] = mapped_column(
        String(32), unique=True, index=True, nullable=False, comment="版本编码(如 2026-11-30-v1)"
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="版本名称")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="版本状态(0:草稿 1:已发布 2:已归档)")
    source_basis: Mapped[str | None] = mapped_column(String(255), default=None, nullable=True, comment="来源依据(源文/决议)")
    node_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="发布时节点总数快照")
    v_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="发布时 V 类节点数快照")
    p_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="发布时 P 类节点数快照")
    published_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="发布时间(UTC)")
    remark: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="备注")

    nodes: Mapped[list["PlatStandardNodeModel"]] = relationship(back_populates="version")


class PlatStandardNodeModel(ModelMixin):
    """平台标准节点（某基线版本下的一行；阶段仅属性标注，严禁阶段单调校验——A-4 跨阶段行序合法）。"""

    __tablename__: str = "plat_standard_node"
    __table_args__ = (
        UniqueConstraint("version_id", "node_code", name="uq_plat_standard_node_version_code"),
        {"comment": "平台标准节点表"},
    )

    version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plat_node_baseline_version.id", ondelete="CASCADE"), index=True, nullable=False, comment="所属基线版本ID"
    )
    node_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="节点编号(A-册-序，如 A-4-11)")
    volume: Mapped[int] = mapped_column(Integer, nullable=False, comment="册号(1~11，与危大类一一对应)")
    seq: Mapped[int] = mapped_column(Integer, nullable=False, comment="全册连续序号(1~999，不补零)")
    category_code: Mapped[str] = mapped_column(String(2), index=True, nullable=False, comment="危大类编码(01~11)")
    stage_code: Mapped[str] = mapped_column(String(2), nullable=False, comment="施工阶段编码(01/02/03，仅属性标注)")
    capture_mode: Mapped[str] = mapped_column(String(1), nullable=False, comment="采集形态(V:视频+照片 P:仅照片，后台手标)")
    min_duty_role: Mapped[str | None] = mapped_column(
        String(2), default=None, nullable=True, comment="最低履职角色(SA/SP/SZ，后台手标，系统不推导)"
    )
    process_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="工序/节点名称")
    risk_desc: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="风险描述")
    supervision_duty: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="监理履职要点")
    capture_timing: Mapped[str | None] = mapped_column(String(512), default=None, nullable=True, comment="采集时机")
    capture_content: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="采集内容")
    related_documents: Mapped[str | None] = mapped_column(String(512), default=None, nullable=True, comment="关联纸质单据")
    sub_table_group: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="子表分组(源文预留，可空)")
    sub_table: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="子表名(源文预留，可空)")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="节点状态(0:启用 1:停用)")

    version: Mapped[PlatNodeBaselineVersionModel] = relationship(back_populates="nodes")
