"""认证域模型：微信 openid 与统一账号的唯一绑定（评审 T-03 / C4）。

- user_id 与 openid 双向唯一：一个账号至多绑定一个 openid，一个 openid 至多绑定一个账号；
- 绑定只能经「账号密码复核」建立（system/auth 微信绑定接口），严禁登录路径自动建号/自动绑定；
- 冲突即拒绝（fail closed）：openid 已绑定其他账号、账号已绑定其他 openid 均返回 409 稳定错误码；
- 绑定关系不做软删复用：解绑（二期）采取物理删除并审计，避免唯一槽位被历史行占用。
"""

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base_model import ModelMixin


class SysUserWxBindingModel(ModelMixin):
    """微信 openid ↔ 统一账号唯一绑定表。"""

    __tablename__: str = "sys_user_wx_binding"
    # 无 status 列：覆盖 ModelMixin 默认的 status 复合索引声明
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_sys_user_wx_binding_user"),
        UniqueConstraint("openid", name="uq_sys_user_wx_binding_openid"),
        {"comment": "微信openid账号绑定表"},
    )

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("sys_user.id", ondelete="CASCADE"), nullable=False, comment="登录账号ID"
    )
    openid: Mapped[str] = mapped_column(String(64), nullable=False, comment="微信小程序 openid")
    unionid: Mapped[str | None] = mapped_column(String(64), default=None, nullable=True, comment="微信 unionid(可空)")
