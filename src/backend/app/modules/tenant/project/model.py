"""项目及项目级任命模型（ADR-001）。

项目角色只能按项目任命：同一成员可在不同项目担任何职；
SP（专监）必须绑定危大类别集合，SZ（总监）覆盖项目全部危大，SA（监理员）以本人任务为范围。
任命停用保留历史，不改写历史证据中的当时角色与归属。
"""

from datetime import date

from sqlalchemy import Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import TenantModelMixin, UserMixin
from app.modules.tenant.member.model import BizTenantMemberModel


class BizProjectModel(TenantModelMixin, UserMixin):
    """租户项目主体（DEC-005 补齐备案号、实开/实竣日期与四态生命周期）。"""

    __tablename__: str = "biz_project"
    __table_args__ = (
        UniqueConstraint("tenant_id", "project_code", name="uq_biz_project_tenant_code"),
        {"comment": "租户项目表"},
    )

    project_code: Mapped[str] = mapped_column(String(32), index=True, nullable=False, comment="项目编码")
    name: Mapped[str] = mapped_column(String(128), nullable=False, comment="项目名称")
    short_name: Mapped[str | None] = mapped_column(String(32), default=None, nullable=True, comment="项目简称")
    status: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, comment="项目状态(0:在监 1:已停工 2:筹备中 3:已竣工[不可逆])"
    )
    project_record_no: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="施工/工程备案号"
    )
    region_province: Mapped[str | None] = mapped_column(String(32), default=None, nullable=True, comment="工程所在省")
    region_city: Mapped[str | None] = mapped_column(String(32), default=None, nullable=True, comment="工程所在市")
    region_district: Mapped[str | None] = mapped_column(String(32), default=None, nullable=True, comment="工程所在区县")
    address: Mapped[str | None] = mapped_column(String(128), default=None, nullable=True, comment="工程详细地址")
    owner_org_name: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="建设单位名称")
    general_contractor_name: Mapped[str | None] = mapped_column(
        String(64), default=None, nullable=True, comment="施工总包单位名称"
    )
    planned_start_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="计划开工日期")
    planned_completion_date: Mapped[date | None] = mapped_column(
        Date, default=None, nullable=True, comment="计划竣工日期"
    )
    actual_start_date: Mapped[date | None] = mapped_column(Date, default=None, nullable=True, comment="实际开工日期")
    actual_completion_date: Mapped[date | None] = mapped_column(
        Date, default=None, nullable=True, comment="实际竣工日期"
    )
    description: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="项目描述")


class BizProjectMemberModel(TenantModelMixin, UserMixin):
    """项目成员任命（SZ 总监 / SP 专监 / SA 监理员）。

    T-08：每成员每项目同一时刻仅 1 条在任任命、每项目同一时刻至多 1 名在任 SZ，
    由服务层「项目行锁＋锁后当前读复查」保证（换任/调岗先卸任再新建，历史卸任行保留快照）；
    故不再使用 (project_id, member_id) 数据库唯一约束（它会把卸任历史行也挡在表外）。
    """

    __tablename__: str = "biz_project_member"
    __table_args__ = (
        Index("ix_biz_project_member_project_member", "project_id", "member_id"),
        {"comment": "项目成员任命表"},
    )

    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    member_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_tenant_member.id", ondelete="RESTRICT"), index=True, nullable=False, comment="租户成员ID"
    )
    role_code: Mapped[str] = mapped_column(String(8), nullable=False, comment="项目角色(SZ:总监 SP:专监 SA:监理员)")
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="任命状态(0:在任 1:卸任)")

    project: Mapped[BizProjectModel] = relationship(foreign_keys=[project_id])
    member: Mapped[BizTenantMemberModel] = relationship(foreign_keys=[member_id])


class BizProjectMemberHazardModel(TenantModelMixin):
    """专监在指定项目内负责的危大类别集合（01~11）。"""

    __tablename__: str = "biz_project_member_hazard"
    __table_args__ = (
        UniqueConstraint("project_member_id", "hazard_code", name="uq_biz_project_member_hazard"),
        {"comment": "专监危大类别负责范围表"},
    )

    project_member_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project_member.id", ondelete="CASCADE"), index=True, nullable=False, comment="项目成员任命ID"
    )
    hazard_code: Mapped[str] = mapped_column(String(2), nullable=False, comment="危大类别编码(01~11)")
