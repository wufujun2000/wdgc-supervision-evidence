"""租户扩展节点与项目基线版本锁定模型（方案甲租户侧，ADR-002 D-1/D-6）。

- biz_tenant_node_ext：租户自定义扩展节点，业务身份 ``A-册-E序``（E 命名空间与平台序号
  天然隔离，基线升级永不撞号）；租户自维护、自标 V/P，平台不审核（与「系统不推导 V/P」一致）；
  ``base_version_id`` 记录创建时对照的平台基线版本，供基线升级差异比对与追溯。
- biz_project_baseline_lock：项目锁定基线版本（每项目一条生效）；采集装配＝
  项目锁定版本节点 ∪ 本租户启用扩展；基线升级不静默改写已锁项目，换版留痕可回溯。
"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base_model import TenantModelMixin, UserMixin
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel


class BizTenantNodeExtModel(TenantModelMixin, UserMixin):
    """租户扩展节点（仅本租户可见可用；阶段同样仅属性标注，禁阶段单调校验）。"""

    __tablename__: str = "biz_tenant_node_ext"
    __table_args__ = (
        UniqueConstraint("tenant_id", "node_code", name="uq_biz_tenant_node_ext_tenant_code"),
        {"comment": "租户扩展节点表"},
    )

    node_code: Mapped[str] = mapped_column(String(16), nullable=False, comment="扩展节点编号(A-册-E序，如 A-4-E1)")
    volume: Mapped[int] = mapped_column(Integer, nullable=False, comment="册号(1~11，扩展挂入的危大类别分册)")
    category_code: Mapped[str] = mapped_column(String(2), index=True, nullable=False, comment="危大类编码(01~11，随册号)")
    stage_code: Mapped[str] = mapped_column(String(2), nullable=False, comment="施工阶段编码(01/02/03，仅属性标注)")
    capture_mode: Mapped[str] = mapped_column(String(1), nullable=False, comment="采集形态(V:视频+照片 P:仅照片，租户手标)")
    min_duty_role: Mapped[str | None] = mapped_column(
        String(2), default=None, nullable=True, comment="最低履职角色(SA/SP/SZ，租户手标，系统不推导)"
    )
    process_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="工序/节点名称")
    risk_desc: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="风险描述")
    supervision_duty: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="监理履职要点")
    capture_timing: Mapped[str | None] = mapped_column(String(512), default=None, nullable=True, comment="采集时机")
    capture_content: Mapped[str | None] = mapped_column(Text, default=None, nullable=True, comment="采集内容")
    related_documents: Mapped[str | None] = mapped_column(String(512), default=None, nullable=True, comment="关联纸质单据")
    base_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plat_node_baseline_version.id", ondelete="RESTRICT"), index=True,
        nullable=False, comment="创建时对照的平台基线版本ID(升级追溯)",
    )
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="节点状态(0:启用 1:停用)")

    base_version: Mapped[PlatNodeBaselineVersionModel] = relationship(foreign_keys=[base_version_id])


class BizProjectBaselineLockModel(TenantModelMixin, UserMixin):
    """项目基线版本锁定（采集任务版本锚点；换版新增记录并把旧记录置为被替换，历史可回溯）。"""

    __tablename__: str = "biz_project_baseline_lock"
    __table_args__ = (
        # 换版历史：同一 (project_id, baseline_version_id) 可多次出现（v1→v2→v1 回退必须成功），
        # 故不设 pair 唯一约束；以 (project_id, status) 索引支撑「当前生效行」查询，
        # 「任意时刻至多一条 status=0」由服务层项目行锁＋锁后复查＋lock_version 乐观锁保证。
        Index("ix_biz_project_baseline_lock_project_status", "project_id", "status"),
        UniqueConstraint("project_id", "lock_version", name="uq_biz_project_baseline_lock_project_version"),
        {"comment": "项目基线版本锁定表"},
    )

    project_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_project.id", ondelete="RESTRICT"), index=True, nullable=False, comment="项目ID"
    )
    baseline_version_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("plat_node_baseline_version.id", ondelete="RESTRICT"), index=True,
        nullable=False, comment="锁定的平台基线版本ID",
    )
    lock_version: Mapped[int] = mapped_column(
        Integer, default=1, nullable=False, comment="项目换锁乐观锁版本号(从1递增)"
    )
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="锁定状态(0:生效 1:被替换)")
    locked_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False, comment="锁定时间(UTC)"
    )
    replaced_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None, nullable=True, comment="被替换时间(UTC)")

    baseline_version: Mapped[PlatNodeBaselineVersionModel] = relationship(foreign_keys=[baseline_version_id])
