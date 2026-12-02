"""平台域审计模型：企业拥有者移交审计（ADR-001，append-only）。"""

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin


class PlatOwnerTransferAuditModel(ModelMixin):
    """企业拥有者移交审计表（平台域，仅追加，不提供修改/删除）。

    覆盖三条所有权产生/变更路径：开通初始化、平台补设/移交、租户侧移交。
    """

    __tablename__: str = "plat_owner_transfer_audit"
    # 无 status 列：覆盖 ModelMixin 默认的 status 复合索引声明
    __table_args__: dict[str, str] = {"comment": "企业拥有者移交审计表"}

    source: Mapped[str] = mapped_column(String(16), nullable=False, comment="发起来源(platform:平台 tenant:租户)")
    operator_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="操作人账号ID")
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True, comment="目标租户ID")
    from_member_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="原企业拥有者成员ID(初始化/补设为空)")
    to_member_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="新企业拥有者成员ID")
    reason: Mapped[str] = mapped_column(Text, nullable=False, comment="移交/初始化原因")
    result: Mapped[str] = mapped_column(String(16), default="success", nullable=False, comment="结果(success/failed)")


class PlatIdentityAuditModel(ModelMixin):
    """第一段身份事件审计表（仅追加，不提供修改/删除）。

    覆盖 DEC-002/B0-收尾 引入的身份流转事件：平台补绑、成员停用（含冻结释放）、
    复职重新启用、冻结光杆 Owner 释放、补设拥有者并解冻、平台受控重置密码、
    微信绑定、项目任命换任。统一身份审计查询视图与导出属评审 T-05 范围，本表只负责留痕；
    detail 仅存放结构化上下文（JSON 字符串），严禁写入密码、Token、验证码等秘密。
    """

    __tablename__: str = "plat_identity_audit"
    # 无 status 列：覆盖 ModelMixin 默认的 status 复合索引声明
    __table_args__: dict[str, str] = {"comment": "身份事件审计表"}

    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="事件类型(member_bind/member_disable/member_release/member_reinstate/owner_release/owner_reinstate_unfreeze/password_reset/wx_bind/appointment_replace)")
    source: Mapped[str] = mapped_column(String(16), nullable=False, comment="发起来源(platform:平台 tenant:租户)")
    operator_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="操作人账号ID")
    tenant_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="目标租户ID(账号级事件为空)")
    member_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="目标租户成员ID")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="目标登录账号ID")
    reason: Mapped[str | None] = mapped_column(Text, nullable=True, comment="操作原因(平台高危操作必填)")
    result: Mapped[str] = mapped_column(String(16), default="success", nullable=False, comment="结果(success/failed)")
    detail: Mapped[str | None] = mapped_column(Text, nullable=True, comment="结构化上下文(JSON，禁止秘密)")
