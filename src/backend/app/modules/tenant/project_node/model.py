"""项目实际节点台账与总监审查批注模型（DEC-005）。

- biz_project_node：项目按工点部位实例化的实际监理节点（允许同一标准节点/扩展节点跨不同工点部位多次添加），
  固化节点编号、形态、最低履职角色等基线快照，采用极简四态（pending / closed_normal / pending_rectify / closed_rectified），
  无审核流与打回机制。
- biz_project_node_review：总监（SZ）在事后/竣工阶段追加的审查批注（只追加，不改写节点四态，已停工/已竣工项目仍允许）。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import TenantModelMixin, UserMixin


class BizProjectNodeModel(TenantModelMixin, UserMixin):
    """项目实际节点台账（极简四态，无审核流）。"""

    __tablename__: str = "biz_project_node"
    __table_args__ = (
        Index("ix_biz_project_node_project_status", "project_id", "node_status"),
        Index("ix_biz_project_node_project_hazard", "project_id", "category_code"),
        Index("ix_biz_project_node_tenant_deleted", "tenant_id", "is_deleted"),
        {"comment": "项目实际节点台账表"},
    )

    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    node_source: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="节点来源(baseline:平台基线 ext:租户扩展)"
    )
    standard_node_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("plat_standard_node.id", ondelete="RESTRICT"), default=None, nullable=True, comment="来源标准节点ID"
    )
    tenant_node_ext_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("biz_tenant_node_ext.id", ondelete="RESTRICT"), default=None, nullable=True, comment="来源租户扩展节点ID"
    )
    baseline_version_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("plat_node_baseline_version.id", ondelete="RESTRICT"),
        default=None,
        nullable=True,
        comment="创建时项目锁定基线版本ID",
    )
    node_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="节点编号快照(A-册-序或A-册-E序)")
    category_code: Mapped[str] = mapped_column(String(2), nullable=False, comment="危大类编码(01~11)")
    stage_code: Mapped[str] = mapped_column(String(2), nullable=False, comment="施工阶段编码(01/02/03)")
    capture_mode: Mapped[str] = mapped_column(String(1), nullable=False, comment="采集形态快照(V/P)")
    min_duty_role: Mapped[str] = mapped_column(String(2), nullable=False, comment="最低履职角色快照(SA/SP/SZ)")
    process_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="工序/节点名称快照")
    site_part: Mapped[str] = mapped_column(String(128), nullable=False, comment="工点/部位(同一节点按工点部位可多次添加)")
    node_status: Mapped[str] = mapped_column(
        String(24),
        default="pending",
        nullable=False,
        comment="节点四态(pending/closed_normal/pending_rectify/closed_rectified)",
    )
    has_defect: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="是否存在问题需整改")
    rectify_deadline: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="整改期限"
    )
    submitted_by_user_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="首次提交人用户ID")
    submitted_role: Mapped[str | None] = mapped_column(String(2), default=None, nullable=True, comment="提交时项目角色(SA/SP/SZ)")
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="首次提交时间"
    )
    submit_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="采集提交说明")
    rectified_by_user_id: Mapped[int | None] = mapped_column(Integer, default=None, nullable=True, comment="整改闭合人用户ID")
    rectified_role: Mapped[str | None] = mapped_column(String(2), default=None, nullable=True, comment="整改闭合时项目角色")
    rectified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None, nullable=True, comment="整改闭合时间"
    )
    rectify_note: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="整改闭合说明")
    description: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="备注")
    lock_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="乐观锁版本号")


class BizProjectNodeReviewModel(TenantModelMixin, UserMixin):
    """项目节点总监审查批注（只追加不改四态；已停工/已竣工项目仍允许）。"""

    __tablename__: str = "biz_project_node_review"
    __table_args__ = (
        Index("ix_biz_project_node_review_node_created", "project_node_id", "created_time"),
        Index("ix_biz_project_node_review_project", "project_id", "created_time"),
        {"comment": "项目节点总监审查批注表"},
    )

    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    project_node_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project_node.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目实际节点ID"
    )
    reviewer_user_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="批注人用户ID(须为项目总监SZ)")
    reviewer_role: Mapped[str] = mapped_column(String(2), default="SZ", nullable=False, comment="批注时项目角色(SZ)")
    review_type: Mapped[str] = mapped_column(
        String(24), default="annotation", nullable=False, comment="批注类型(annotation:审查批注)"
    )
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="总监审查批注正文")
    project_status_at_review: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="批注时项目状态快照(0:在监 1:已停工 2:筹备中 3:已竣工)"
    )
