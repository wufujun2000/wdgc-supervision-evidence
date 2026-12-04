"""租户成员与企业拥有者/管理员模型（ADR-001）。

- biz_tenant_member：账号在某企业中的成员身份，(tenant_id, user_id) 唯一（替代 B0 的 user_id 单列唯一）；
- biz_tenant_owner：每租户恰好一条有效所有权记录（tenant_id 唯一＋version 乐观锁），
  只能经开通初始化或专门移交变更，不出现在普通授权列表；
- biz_tenant_admin / biz_tenant_admin_permission：企业管理员及其独立可委托权限授予。
严禁把租户角色或项目角色写入平台原生 sys_user_roles。
"""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Computed, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.core.base_model import TenantModelMixin, UserMixin

if TYPE_CHECKING:
    from app.modules.system.user.model import UserModel


class BizTenantMemberModel(TenantModelMixin, UserMixin):
    """租户成员表（统一账号 sys_user 在某企业中的成员身份）。"""

    __tablename__: str = "biz_tenant_member"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_biz_tenant_member_tenant_user"),
        # D-01/DEC-005：同企业内工号唯一且系统自动生成、不可手改
        UniqueConstraint("tenant_id", "emp_no", name="uq_biz_tenant_member_tenant_emp_no"),
        # DEC-002 在职单企业唯一的数据库兜底：status=0 且未删除时 guard=user_id，
        # 唯一约束保证同一账号全平台至多一条有效成员记录；停用/删除后 guard 为 NULL 释放槽位。
        UniqueConstraint("active_user_guard", name="uq_biz_tenant_member_active_user_guard"),
        {"comment": "租户成员表"},
    )

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sys_user.id", ondelete="RESTRICT"), index=True, nullable=False, comment="登录账号ID"
    )
    emp_no: Mapped[str] = mapped_column(
        String(32),
        default=lambda: f"EMP-{uuid.uuid4().hex[:8].upper()}",
        nullable=False,
        comment="企业内工号(系统自动生成，唯一不可手改)",
    )
    status: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="成员状态(0:正常 1:停用)")
    active_user_guard: Mapped[int | None] = mapped_column(
        Integer,
        Computed("CASE WHEN status = 0 AND is_deleted = FALSE THEN user_id ELSE NULL END"),
        nullable=True,
        comment="在职单企业唯一守卫(生成列，禁止手写)",
    )

    user: Mapped["UserModel"] = relationship(foreign_keys=[user_id])

    @validates("emp_no")
    def _ensure_emp_no(self, _key: str, value: str | None) -> str:
        """禁止空工号入库（兼容旧测试传入 None）：缺省自动生成 EMP-XXXXXXXX。"""
        if value is None or not str(value).strip():
            return f"EMP-{uuid.uuid4().hex[:8].upper()}"
        return str(value).strip()


class BizTenantOwnerModel(TenantModelMixin, UserMixin):
    """企业拥有者单持有人记录：tenant_id 唯一＋version 并发控制。

    所有权身份由该记录派生，不在普通角色表中保存可产生多条 Owner 的记录。
    """

    __tablename__: str = "biz_tenant_owner"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_biz_tenant_owner_tenant"),
        {"comment": "企业拥有者单持有人记录表"},
    )

    member_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_tenant_member.id", ondelete="RESTRICT"), nullable=False, comment="当前企业拥有者成员ID"
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False, comment="所有权版本(乐观锁)")

    member: Mapped[BizTenantMemberModel] = relationship(foreign_keys=[member_id])


class BizTenantAdminModel(TenantModelMixin, UserMixin):
    """企业管理员（0~N 名，权限单独授予；当前 Owner 不得作为目标）。"""

    __tablename__: str = "biz_tenant_admin"
    __table_args__ = (
        UniqueConstraint("tenant_id", "member_id", name="uq_biz_tenant_admin_tenant_member"),
        {"comment": "租户企业管理员表"},
    )

    member_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_tenant_member.id", ondelete="RESTRICT"), index=True, nullable=False, comment="租户成员ID"
    )

    member: Mapped[BizTenantMemberModel] = relationship(foreign_keys=[member_id])


class BizTenantAdminPermissionModel(TenantModelMixin):
    """企业管理员权限授予（仅 delegable 权限；owner_only 永不入此表）。"""

    __tablename__: str = "biz_tenant_admin_permission"
    __table_args__ = (
        UniqueConstraint("admin_id", "permission_code", name="uq_biz_tenant_admin_permission"),
        {"comment": "企业管理员权限授予表"},
    )

    admin_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("biz_tenant_admin.id", ondelete="CASCADE"), index=True, nullable=False, comment="企业管理员ID"
    )
    permission_code: Mapped[str] = mapped_column(String(64), nullable=False, comment="权限标识")
