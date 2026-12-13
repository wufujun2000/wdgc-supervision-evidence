"""租户成员与所有权服务（ADR-001 / DEC-002）。

execute_owner_transfer 为平台侧与租户侧共用的原子移交：
- 单持有人记录 version 乐观锁（rowcount≠1 → 409），任何时刻不产生零 Owner 或双 Owner 的已提交状态；
- 同事务写 plat_owner_transfer_audit（append-only）；
- 双方旧会话清退（三键），新权限立即生效；原 Owner 不自动保留 Admin，项目任命与历史归属不变。

DEC-002 跨企业流转闭环（本模块为唯一实现点，四类入口共用）：
- ensure_single_active_membership：账号行锁＋锁后当前读复查「在职单企业唯一」，
  biz_tenant_member.active_user_guard 生成列唯一约束作数据库兜底；
- disable_member_core：停用同事务撤销当前 Admin/权限、卸任全部在任项目任命（保留快照）、
  冻结光杆 Owner 受控特例释放，再清退会话；
- 全局锁序：sys_user 账号行 → biz_tenant_member 成员行 → biz_tenant_owner/项目任命，
  所有入口按此顺序取锁，禁止反向。
"""

import json
import uuid

from redis.asyncio.client import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common import error_codes
from app.common.enums import RET, RedisInitKeyConfig
from app.core.base_schema import AuthSchema
from app.core.exceptions import CustomException
from app.core.logger import logger
from app.core.redis_crud import RedisCURD
from app.core.tenant_context import cleared_tenant_context
from app.core.tenant_permission import PLATFORM_OWNER_TRANSFER_PERMISSION
from app.modules.platform.enterprise.crud import EnterpriseCRUD
from app.modules.system.user.crud import UserCRUD
from app.modules.system.user.model import UserModel
from app.modules.tenant.member.model import BizTenantAdminModel, BizTenantMemberModel, BizTenantOwnerModel

from .crud import AuditCRUD, MemberCRUD
from .model import PlatIdentityAuditModel, PlatOwnerTransferAuditModel
from .schema import MemberBindSchema, MemberOutSchema, OwnerTransferOutSchema


def for_update_suffix(db: AsyncSession) -> str:
    """MySQL/PostgreSQL 锁后当前读；SQLite 无行锁语法，由真实 MySQL 交错测试验证互斥。"""
    return " FOR UPDATE" if db.get_bind().dialect.name in {"mysql", "postgresql"} else ""


async def lock_member_for_update(db: AsyncSession, member_id: int, tenant_id: int | None = None):
    """按共同顺序先锁成员，再以当前读返回成员及统一账号状态。"""
    from sqlalchemy import text

    params = {"id": member_id}
    tenant_clause = ""
    if tenant_id is not None:
        tenant_clause = " AND tenant_id = :tenant_id"
        params["tenant_id"] = tenant_id
    await db.execute(text(f"UPDATE biz_tenant_member SET status = status WHERE id = :id{tenant_clause}"), params)
    row = await db.execute(
        text(
            "SELECT m.id AS id, m.tenant_id AS tenant_id, m.user_id AS user_id, m.status AS status,"
            " m.is_deleted AS is_deleted, u.status AS user_status, u.is_deleted AS user_deleted,"
            " u.is_superuser AS user_superuser"
            " FROM biz_tenant_member m JOIN sys_user u ON u.id = m.user_id"
            f" WHERE m.id = :id{tenant_clause}{for_update_suffix(db)}"
        ),
        params,
    )
    return row.mappings().first()


async def get_current_owner_row(db: AsyncSession, tenant_id: int, *, for_update: bool = False):
    """目标租户 Owner 裸 SQL 查询，不受操作者租户上下文过滤。"""
    from sqlalchemy import text

    suffix = for_update_suffix(db) if for_update else ""
    return (
        await db.execute(
            text(
                "SELECT id, member_id, version, tenant_id FROM biz_tenant_owner"
                f" WHERE tenant_id = :tenant_id AND is_deleted = FALSE{suffix}"
            ),
            {"tenant_id": tenant_id},
        )
    ).mappings().first()


# DEC-002 统一提示文案：四入口 409 拦截共用，产品/前端按 error_code 分支
SINGLE_ACTIVE_CONFLICT_MSG = "该账号当前已在其他企业任职，须先由原企业停用成员关系（或原企业已冻结时由平台超管释放）后再加入。"


async def lock_user_row(db: AsyncSession, user_id: int):
    """账号级行锁＋锁后当前读（全局锁序第一环）：串行化该账号全部成员关系变更。"""
    from sqlalchemy import text

    await db.execute(text("UPDATE sys_user SET status = status WHERE id = :id"), {"id": user_id})
    row = await db.execute(
        text(
            "SELECT id, username, name, status, is_deleted, is_superuser FROM sys_user"
            f" WHERE id = :id{for_update_suffix(db)}"
        ),
        {"id": user_id},
    )
    return row.mappings().first()


_PLATFORM_ROLE_CODES = ("SUPER_ADMIN", "SUPERADMIN", "ADMIN", "SYSADMIN")


async def ensure_not_platform_account(db: AsyncSession, user_id: int, *, is_superuser: bool | None = None) -> None:
    """B-04：严禁将平台账号（SUPERADMIN / SYSADMIN 或持有 module_platform:* 菜单角色）绑入任何企业成员。"""
    from sqlalchemy import text

    if is_superuser is None:
        row = (
            await db.execute(text("SELECT is_superuser FROM sys_user WHERE id = :uid"), {"uid": user_id})
        ).mappings().first()
        is_superuser = bool(row and row["is_superuser"])
    if is_superuser:
        raise CustomException(
            msg="平台超管/系统管理员账号禁止加入租户成员",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN,
        )
    has_platform_role = (
        await db.execute(
            text(
                "SELECT r.id FROM sys_role r"
                " JOIN sys_user_roles ur ON ur.role_id = r.id"
                " LEFT JOIN sys_role_menus rm ON rm.role_id = r.id"
                " LEFT JOIN sys_menu m ON m.id = rm.menu_id AND m.is_deleted = FALSE"
                " WHERE ur.user_id = :uid AND r.status = 0 AND r.is_deleted = FALSE"
                " AND (r.code IN ('SUPER_ADMIN', 'SUPERADMIN', 'ADMIN', 'SYSADMIN')"
                "      OR m.permission LIKE 'module_platform:%')"
                " LIMIT 1"
            ),
            {"uid": user_id},
        )
    ).scalars().first()
    if has_platform_role is not None:
        raise CustomException(
            msg="平台系统管理员/运维账号禁止加入租户成员（平台域与租户域严格隔离）",
            code=RET.FORBIDDEN.code,
            error_code=error_codes.PLATFORM_ACCOUNT_TENANT_BIND_FORBIDDEN,
        )


async def ensure_single_active_membership(db: AsyncSession, user_id: int) -> None:
    """在职单企业唯一校验（DEC-002 四入口共用）：账号行锁＋锁后当前读复查。

    锁后复查读取的是最新已提交状态（InnoDB 锁定读/PG 当前读），并发绑定仅一成；
    active_user_guard 生成列唯一约束作数据库兜底（见 flush_or_conflict）。
    """
    user = await lock_user_row(db, user_id)
    if not user or user["is_deleted"]:
        raise CustomException(msg="绑定用户不存在", code=RET.NOT_FOUND.code)
    from sqlalchemy import text

    conflict = (
        await db.execute(
            text(
                "SELECT m.id, m.tenant_id FROM biz_tenant_member m"
                " WHERE m.user_id = :uid AND m.status = 0 AND m.is_deleted = FALSE"
                f" ORDER BY m.id LIMIT 1{for_update_suffix(db)}"
            ),
            {"uid": user_id},
        )
    ).mappings().first()
    if conflict:
        raise CustomException(
            msg=SINGLE_ACTIVE_CONFLICT_MSG,
            code=RET.CONFLICT.code,
            error_code=error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT,
        )


async def flush_or_conflict(db: AsyncSession) -> None:
    """flush 并把在职单企业守卫唯一约束冲突翻译为稳定 409（数据库兜底路径）。"""
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        if "uq_biz_tenant_member_active_user_guard" in str(exc):
            raise CustomException(
                msg=SINGLE_ACTIVE_CONFLICT_MSG,
                code=RET.CONFLICT.code,
                error_code=error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT,
            ) from exc
        raise


async def write_identity_audit(
    db: AsyncSession,
    *,
    event_type: str,
    source: str,
    operator_user_id: int | None,
    tenant_id: int | None = None,
    member_id: int | None = None,
    user_id: int | None = None,
    reason: str | None = None,
    result: str = "success",
    detail: dict | None = None,
) -> None:
    """身份事件审计（append-only，随业务事务提交；detail 严禁写入秘密）。"""
    db.add(
        PlatIdentityAuditModel(
            event_type=event_type,
            source=source,
            operator_user_id=operator_user_id,
            tenant_id=tenant_id,
            member_id=member_id,
            user_id=user_id,
            reason=reason,
            result=result,
            detail=json.dumps(detail, ensure_ascii=False) if detail else None,
        )
    )
    await db.flush()


async def revoke_member_current_grants(db: AsyncSession, *, tenant_id: int, member_id: int) -> dict:
    """停用同事务剥离「当前在任状态」（评审 T-02）：撤销 Admin 及权限、卸任全部在任项目任命。

    任命行保留 role_code 与危大范围快照（status=1 卸任），历史履职与审计归属不改写。
    返回被剥离状态的快照（供审计 detail）。
    """
    from sqlalchemy import bindparam, text

    admin_rows = (
        (
            await db.execute(
                text(f"SELECT id FROM biz_tenant_admin WHERE member_id = :mid AND is_deleted = FALSE{for_update_suffix(db)}"),
                {"mid": member_id},
            )
        )
        .scalars()
        .all()
    )
    if admin_rows:
        await db.execute(
            text("DELETE FROM biz_tenant_admin_permission WHERE admin_id IN :ids").bindparams(bindparam("ids", expanding=True)),
            {"ids": admin_rows},
        )
        await db.execute(
            text("DELETE FROM biz_tenant_admin WHERE id IN :ids").bindparams(bindparam("ids", expanding=True)),
            {"ids": admin_rows},
        )

    appointment_rows = (
        (
            await db.execute(
                text(
                    "SELECT id, project_id, role_code FROM biz_project_member"
                    f" WHERE tenant_id = :tid AND member_id = :mid AND status = 0 AND is_deleted = FALSE{for_update_suffix(db)}"
                ),
                {"tid": tenant_id, "mid": member_id},
            )
        )
        .mappings()
        .all()
    )
    if appointment_rows:
        await db.execute(
            text("UPDATE biz_project_member SET status = 1 WHERE id IN :ids").bindparams(bindparam("ids", expanding=True)),
            {"ids": [row["id"] for row in appointment_rows]},
        )
    return {
        "revoked_admin": bool(admin_rows),
        "retired_appointments": [
            {"appointment_id": row["id"], "project_id": row["project_id"], "role_code": row["role_code"]}
            for row in appointment_rows
        ],
    }


async def get_enterprise_status_row(db: AsyncSession, tenant_id: int, *, for_update: bool = False):
    """目标企业状态裸 SQL 查询（平台域操作者不受租户钩子过滤）。"""
    from sqlalchemy import text

    suffix = for_update_suffix(db) if for_update else ""
    return (
        await db.execute(
            text(f"SELECT id, status FROM plat_enterprise WHERE id = :tid AND is_deleted = FALSE{suffix}"),
            {"tid": tenant_id},
        )
    ).mappings().first()


async def disable_member_core(
    db: AsyncSession,
    *,
    member,
    source: str,
    operator_user_id: int | None,
    reason: str | None,
    allow_frozen_owner_release: bool = False,
) -> tuple[int, bool]:
    """停用成员核心（平台/租户/冻结释放共用；调用方已完成权限校验并持有成员行锁）。

    同一事务内：Owner 分支裁决（启用中 403 / 冻结有其他有效成员 409 / 冻结光杆特例释放）
    → 撤销当前 Admin/权限 → 卸任全部在任项目任命（保留快照）→ 停用成员行 → 身份审计。
    冻结光杆 Owner 特例释放为平台超管专责（DEC-002 Q3），`allow_frozen_owner_release`
    仅平台路径置 True，租户路径 fail closed。
    幂等：成员已是停用状态时直接返回，不重复写审计。

    返回:
    - tuple[int, bool]: (目标账号ID, 本次是否发生状态变更)；会话清退由调用方在 commit 后执行。
    """
    from sqlalchemy import text

    tenant_id = member["tenant_id"]
    member_id = member["id"]
    target_user_id = member["user_id"]
    if member["status"] != 0:
        return target_user_id, False

    enterprise = await get_enterprise_status_row(db, tenant_id)
    enterprise_frozen = bool(enterprise and enterprise["status"] == 0)
    released_owner = False
    # 锁序：成员行（调用方已持）→ 企业行 → Owner 行；与「补设拥有者并解冻」保持一致，防死锁。
    owner_peek = await get_current_owner_row(db, tenant_id)
    if owner_peek and owner_peek["member_id"] == member_id:
        locked_enterprise = await get_enterprise_status_row(db, tenant_id, for_update=True)
        owner = await get_current_owner_row(db, tenant_id, for_update=True)
        if owner and owner["member_id"] == member_id:
            if locked_enterprise and locked_enterprise["status"] == 1:
                raise CustomException(
                    msg="企业拥有者须先移交所有权，禁止直接停用",
                    code=RET.FORBIDDEN.code,
                    error_code=error_codes.OWNER_MUST_TRANSFER_FIRST,
                )
            if not allow_frozen_owner_release:
                # 冻结光杆 Owner 特例释放为平台超管专责（DEC-002 Q3），租户路径 fail closed
                raise CustomException(
                    msg="企业拥有者须先移交所有权，禁止直接停用",
                    code=RET.FORBIDDEN.code,
                    error_code=error_codes.OWNER_MUST_TRANSFER_FIRST,
                )
            # 冻结企业：仍有其他有效成员 → 强制先平台兜底移交（方案 A 拦截）
            other_active = (
                await db.execute(
                    text(
                        "SELECT COUNT(*) FROM biz_tenant_member"
                        " WHERE tenant_id = :tid AND id != :mid AND status = 0 AND is_deleted = FALSE"
                    ),
                    {"tid": tenant_id, "mid": member_id},
                )
            ).scalar_one()
            if other_active:
                raise CustomException(
                    msg="该冻结企业仍有其他有效成员，须先由平台执行兜底移交后再停用释放",
                    code=RET.CONFLICT.code,
                    error_code=error_codes.FROZEN_OWNER_RELEASE_REQUIRES_TRANSFER,
                )
            # 方案 B：冻结且无其他有效成员 → 受控特例释放 Owner（企业进入「冻结-待补齐拥有者」）。
            # Owner 为当前态单持有人记录，物理删除即「无 Owner」状态（与开通初始化前一致），
            # 历史由 plat_owner_transfer_audit / plat_identity_audit 留痕。
            await db.execute(text("DELETE FROM biz_tenant_owner WHERE tenant_id = :tid"), {"tid": tenant_id})
            released_owner = True

    snapshot = await revoke_member_current_grants(db, tenant_id=tenant_id, member_id=member_id)
    await db.execute(text("UPDATE biz_tenant_member SET status = 1 WHERE id = :id AND status = 0"), {"id": member_id})

    if released_owner:
        event_type = "owner_release"
    elif enterprise_frozen:
        event_type = "member_release"
    else:
        event_type = "member_disable"
    await write_identity_audit(
        db,
        event_type=event_type,
        source=source,
        operator_user_id=operator_user_id,
        tenant_id=tenant_id,
        member_id=member_id,
        user_id=target_user_id,
        reason=reason,
        detail={**snapshot, "released_owner": released_owner},
    )
    return target_user_id, True


async def generate_tenant_emp_no(db: AsyncSession, tenant_id: int) -> str:
    """生成企业内唯一工号（EMP-{8HEX}），查重包含历史已停用/软删记录，严禁复用他人历史工号。"""
    from sqlalchemy import text

    for _ in range(32):
        candidate = f"EMP-{uuid.uuid4().hex[:8].upper()}"
        exists = (
            await db.execute(
                text("SELECT id FROM biz_tenant_member WHERE tenant_id = :tid AND emp_no = :emp_no LIMIT 1"),
                {"tid": tenant_id, "emp_no": candidate},
            )
        ).first()
        if not exists:
            return candidate
    raise CustomException(msg="自动生成企业工号失败，请重试", code=RET.ERROR.code)


async def purge_user_sessions(redis: Redis, user_ids: set[int]) -> int:
    """清退指定账号的全部会话（USER_SESSION/ACCESS/REFRESH 三键）。"""
    return await purge_user_sessions_by_client(redis, user_ids, client=None)


async def purge_user_sessions_by_client(redis: Redis, user_ids: set[int], *, client: str | None = None) -> int:
    """按端型（或全端 client=None）清退指定账号会话（USER_SESSION/ACCESS/REFRESH 三键）。"""
    if not user_ids:
        return 0
    crud = RedisCURD(redis)
    keys = await crud.get_keys(f"{RedisInitKeyConfig.USER_SESSION.key}:*")
    purged = 0
    for key in keys:
        key_str = key.decode() if isinstance(key, bytes) else str(key)
        raw = await crud.get(key_str)
        if not raw:
            continue
        try:
            session_info = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(session_info, dict) or session_info.get("user_id") not in user_ids:
            continue
        if client is not None and session_info.get("client") != client:
            continue
        session_id = key_str.rsplit(":", 1)[-1]
        await crud.delete(
            f"{RedisInitKeyConfig.USER_SESSION.key}:{session_id}",
            f"{RedisInitKeyConfig.ACCESS_TOKEN.key}:{session_id}",
            f"{RedisInitKeyConfig.REFRESH_TOKEN.key}:{session_id}",
        )
        purged += 1
    return purged


async def execute_owner_transfer(
    db: AsyncSession,
    redis: Redis,
    *,
    tenant_id: int,
    target_member_id: int,
    operator_user_id: int | None,
    source: str,
    reason: str,
    defer_session_purge: bool = False,
    purge_user_ids_out: set[int] | None = None,
) -> OwnerTransferOutSchema:
    """原子所有权移交（平台/租户共用；调用方负责发起方权限与冻结规则校验）。"""
    if source not in ("platform", "tenant"):
        raise CustomException(msg="非法移交来源", code=RET.ERROR.code)

    from sqlalchemy import text

    # 共同锁顺序：先锁目标成员，再读/改 Owner；锁后以当前读同时校验成员及统一账号状态。
    target = await lock_member_for_update(db, target_member_id)
    if not target or target["is_deleted"] or target["user_deleted"]:
        raise CustomException(msg="目标成员不存在", code=RET.NOT_FOUND.code)
    await ensure_not_platform_account(db, target["user_id"], is_superuser=bool(target["user_superuser"]))
    if target["tenant_id"] != tenant_id:
        raise CustomException(msg="目标必须是本租户的有效成员，禁止跨租户移交", code=RET.FORBIDDEN.code)
    if target["status"] != 0 or target["user_status"] != 0:
        raise CustomException(msg="目标成员或账号已停用，不能成为企业拥有者", code=RET.FORBIDDEN.code)

    # 保留 version 乐观锁：并发移交只允许一个成功；裸 SQL 不受操作者租户上下文过滤。
    owner = await get_current_owner_row(db, tenant_id)
    if owner and owner["member_id"] == target_member_id:
        raise CustomException(msg="目标成员已是当前企业拥有者", code=RET.CONFLICT.code)
    from_member_id = owner["member_id"] if owner else None

    if owner:
        # version 乐观锁：并发移交仅一个成功，其余 409（防双 Owner/零 Owner）
        new_version = owner["version"] + 1
        result = await db.execute(
            text("UPDATE biz_tenant_owner SET member_id = :new, version = :v WHERE tenant_id = :t AND version = :expected"),
            {"new": target_member_id, "v": new_version, "t": tenant_id, "expected": owner["version"]},
        )
        if result.rowcount != 1:
            raise CustomException(msg="所有权已变更，请刷新后重试", code=RET.CONFLICT.code)
    else:
        # 无 Owner（开通初始化/平台补设）：tenant_id 唯一约束兜底并发补设
        db.add(BizTenantOwnerModel(tenant_id=tenant_id, member_id=target_member_id, version=1))
        new_version = 1

    # 成员仍由本事务入口处的行锁保护；后续 Admin 清理与 Owner 变更同提交。
    # B-01：清除原 Owner 与新 Owner 的普通 Admin 记录及权限（需要 Admin 由新 Owner 事后另行授权）。
    # 与 Owner 读写同用 text() 裸 SQL：操作者可能属于其他租户，不能被钩子过滤成不清理目标租户的 Admin。
    admin_member_ids = [mid for mid in (from_member_id, target_member_id) if mid is not None]
    if admin_member_ids:
        from sqlalchemy import bindparam

        admin_rows = (
            (
                await db.execute(
                    text(f"SELECT id FROM biz_tenant_admin WHERE member_id IN :ids{for_update_suffix(db)}").bindparams(
                        bindparam("ids", expanding=True)
                    ),
                    {"ids": admin_member_ids},
                )
            )
            .scalars()
            .all()
        )
        if admin_rows:
            await db.execute(
                text("DELETE FROM biz_tenant_admin_permission WHERE admin_id IN :ids").bindparams(bindparam("ids", expanding=True)),
                {"ids": admin_rows},
            )
            await db.execute(
                text("DELETE FROM biz_tenant_admin WHERE id IN :ids").bindparams(bindparam("ids", expanding=True)),
                {"ids": admin_rows},
            )

    db.add(
        PlatOwnerTransferAuditModel(
            source=source,
            operator_user_id=operator_user_id,
            tenant_id=tenant_id,
            from_member_id=from_member_id,
            to_member_id=target_member_id,
            reason=reason,
            result="success",
        )
    )
    await db.flush()

    # 双方旧会话清退，新权限立即生效；账号本身、项目任命与历史归属不变
    user_ids = {target["user_id"]}
    if from_member_id is not None:
        old_user_id = (
            await db.execute(text("SELECT user_id FROM biz_tenant_member WHERE id = :id"), {"id": from_member_id})
        ).scalar_one_or_none()
        if old_user_id is not None:
            user_ids.add(old_user_id)
    if purge_user_ids_out is not None:
        purge_user_ids_out.update(user_ids)
    if not defer_session_purge:
        purged = await purge_user_sessions(redis, user_ids)
        logger.info("所有权移交完成: tenant={}, from={}, to={}, 清退会话数={}", tenant_id, from_member_id, target_member_id, purged)
    else:
        logger.info("所有权移交事务写入完成（待提交后清退会话）: tenant={}, from={}, to={}", tenant_id, from_member_id, target_member_id)
    return OwnerTransferOutSchema(tenant_id=tenant_id, from_member_id=from_member_id, to_member_id=target_member_id, version=new_version)


async def audit_transfer_failure(
    *, tenant_id: int, target_member_id: int, operator_user_id: int | None, source: str, reason: str, result: str = "failed"
) -> None:
    """M-11：失败/冲突移交的独立短事务审计（业务事务回滚也不丢审计）。

    OperationLogRoute 只在原处理器正常返回时记录，覆盖不了 CustomException 的结构化 from/to/result。
    """
    from app.core.database import async_db_session

    async with async_db_session() as session, session.begin():
        owner = await get_current_owner_row(session, tenant_id)
        session.add(
            PlatOwnerTransferAuditModel(
                source=source,
                operator_user_id=operator_user_id,
                tenant_id=tenant_id,
                from_member_id=owner.member_id if owner else None,
                to_member_id=target_member_id,
                reason=reason,
                result=result,
            )
        )


async def create_login_account(auth: AuthSchema, db: AsyncSession, account):
    """新建登录账号（开通/新增成员共用）：基线哈希＋种子 USER 角色（data_scope=1 仅本人）。

    无角色用户在原生数据权限下连 current/info 自查都受限；租户域业务不受平台 Permission 影响。
    """
    from sqlalchemy import select

    from app.modules.platform.enterprise.schema import AdminAccountSchema
    from app.modules.system.role.model import RoleModel
    from app.modules.system.user.model import UserModel, UserRolesModel
    from app.utils.password_util import PwdUtil

    if not isinstance(account, AdminAccountSchema):
        raise CustomException(msg="账号参数无效", code=RET.ERROR.code)

    # M-10：跨账号/种子角色查询必须系统级精确匹配，不能被操作者平台 DATA_SCOPE_SELF 误拦
    if (
        await db.execute(select(UserModel.id).where(UserModel.username == account.username, UserModel.is_deleted == False))  # noqa: E712
    ).scalars().first():
        raise CustomException(msg="已存在相同用户名称的账号", code=RET.DATAEXIST.code)
    if account.mobile:
        # T-03：规范化手机号全平台唯一（与 uq_sys_user_mobile 同口径，软删账号仍占用）
        from app.common import error_codes

        if (await db.execute(select(UserModel.id).where(UserModel.mobile == account.mobile))).scalars().first():
            raise CustomException(
                msg="该手机号已被其他账号使用",
                code=RET.CONFLICT.code,
                error_code=error_codes.MOBILE_ALREADY_EXISTS,
            )
    raw_password = account.password
    initial_password: str | None = None
    if raw_password is None:
        raw_password = PwdUtil.generate_strong_password()
        initial_password = raw_password
    new_user = await UserCRUD(auth, db).create(
        data={
            "username": account.username,
            "name": account.name,
            "mobile": account.mobile,
            "password": await PwdUtil.ahash_password(password=raw_password),
            "is_superuser": False,
            "status": 0,
            # 一次性初始密码：首次登录强制改密（评审 T-04）
            "pwd_must_change": initial_password is not None,
        }
    )
    default_role = (
        await db.execute(select(RoleModel).where(RoleModel.code == "USER", RoleModel.is_deleted == False))  # noqa: E712
    ).scalars().first()
    if default_role:
        db.add(UserRolesModel(user_id=new_user.id, role_id=default_role.id))
        await db.flush()
    else:
        logger.warning("种子角色 USER（普通用户）缺失，账号 {} 未分配默认角色", new_user.username)
    return new_user, initial_password


async def verify_transfer_password(db: AsyncSession, redis: Redis, *, operator_user_id: int, password: str) -> None:
    """所有权移交密码复核（评审 T-04）：与登录共用账号级 5 错锁 15 分钟计数。

    控制器层在调用移交服务前执行；复核失败不产生移交审计（由操作日志留痕），
    明文密码绝不入日志。锁定期内即使密码正确也 fail closed。
    """
    from app.modules.system.auth.service import verify_operator_password

    await verify_operator_password(db, redis, user_id=operator_user_id, password=password)


class MemberService:
    """平台侧成员管理：列表/补绑/停用/移交/审计（仅超管或平台专门权限）。"""

    def __init__(self, auth: AuthSchema, db: AsyncSession) -> None:
        self.auth = auth
        self.db = db

    def _require_superadmin(self) -> None:
        if not self.auth.user.is_superuser:
            raise CustomException(msg="仅平台管理员可操作", code=RET.FORBIDDEN.code)

    def _require_transfer_permission(self) -> None:
        """平台移交专门权限：默认仅 SUPERADMIN；预留 module_platform:enterprise:transfer 平台角色授予。"""
        if self.auth.user.is_superuser or PLATFORM_OWNER_TRANSFER_PERMISSION in self.auth.permissions:
            return
        raise CustomException(msg="缺少平台所有权移交权限", code=RET.FORBIDDEN.code)

    def _require_member_read_permission(self) -> None:
        """候选成员读取：超管或具有移交专门权限的平台账号（移交弹窗需要候选列表）。"""
        if self.auth.user.is_superuser or PLATFORM_OWNER_TRANSFER_PERMISSION in self.auth.permissions:
            return
        raise CustomException(msg="缺少平台成员读取权限", code=RET.FORBIDDEN.code)

    def _require_audit_permission(self) -> None:
        """所有权审计读取：超管或持有菜单按钮权限 module_platform:enterprise:audit 的平台账号（F-03/E2-04）。"""
        if self.auth.user.is_superuser or "module_platform:enterprise:audit" in self.auth.permissions:
            return
        raise CustomException(msg="缺少平台所有权审计权限", code=RET.FORBIDDEN.code)

    async def list_by_tenant(self, tenant_id: int) -> list[MemberOutSchema]:
        self._require_member_read_permission()
        with cleared_tenant_context():
            await EnterpriseCRUD(self.auth, self.db).get_or_404(id=tenant_id, msg="企业租户不存在")
            members = await MemberCRUD(self.auth, self.db).get_list(search={"tenant_id": tenant_id}, preload=["user"])
            owner = await get_current_owner_row(self.db, tenant_id)
            admin_member_ids = set(
                (
                    await self.db.execute(
                        select(BizTenantAdminModel.member_id).where(
                            BizTenantAdminModel.tenant_id == tenant_id, BizTenantAdminModel.is_deleted == False  # noqa: E712
                        )
                    )
                )
                .scalars()
                .all()
            )
            result: list[MemberOutSchema] = []
            for member in members:
                out = MemberOutSchema.model_validate(member)
                if member.user:
                    out.username = member.user.username
                    out.name = member.user.name
                out.is_owner = bool(owner and owner.member_id == member.id)
                out.is_admin = member.id in admin_member_ids
                result.append(out)
            return result

    async def bind(self, tenant_id: int, data: MemberBindSchema, redis: Redis) -> MemberOutSchema:
        """平台补绑成员（DEC-002 入口②，含 T-07 正常企业受控兜底）：必填原因＋在职单企业校验＋审计。

        无 Owner 的启用中租户首名成员自动补 Owner（开通初始化路径之一）；
        冻结企业禁止普通补绑（走「补设拥有者并解冻」原子入口）。
        """
        self._require_superadmin()
        purge_ids: set[int] = set()
        with cleared_tenant_context():
            enterprise = await EnterpriseCRUD(self.auth, self.db).get_or_404(id=tenant_id, msg="企业租户不存在")
            if enterprise.status != 1:
                raise CustomException(msg="企业租户已被冻结，禁止绑定用户", code=RET.FORBIDDEN.code)
            user = await UserCRUD(self.auth, self.db).get(id=data.user_id)
            if not user:
                raise CustomException(msg="绑定用户不存在", code=RET.NOT_FOUND.code)
            await ensure_not_platform_account(self.db, user.id, is_superuser=user.is_superuser)
            if user.status != 0:
                raise CustomException(msg="绑定账号已停用，不能加入租户成员", code=RET.FORBIDDEN.code)
            # 锁序：账号行锁＋锁后复查在职单企业唯一（并发绑定仅一成）
            await ensure_single_active_membership(self.db, data.user_id)
            if await MemberCRUD(self.auth, self.db).get(tenant_id=tenant_id, user_id=data.user_id):
                raise CustomException(msg="该账号已是本租户成员", code=RET.CONFLICT.code)

            emp_no = await generate_tenant_emp_no(self.db, tenant_id)
            try:
                async with self.db.begin_nested():
                    member = await MemberCRUD(self.auth, self.db).create(
                        data={"tenant_id": tenant_id, "user_id": data.user_id, "emp_no": emp_no, "status": 0}
                    )
            except IntegrityError as exc:
                if "uq_biz_tenant_member_active_user_guard" in str(exc):
                    raise CustomException(
                        msg=SINGLE_ACTIVE_CONFLICT_MSG,
                        code=RET.CONFLICT.code,
                        error_code=error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT,
                    ) from exc
                raise
            if not await get_current_owner_row(self.db, tenant_id):
                await execute_owner_transfer(
                    self.db,
                    redis,
                    tenant_id=tenant_id,
                    target_member_id=member.id,
                    operator_user_id=self.auth.user.id,
                    source="platform",
                    reason="平台补设企业拥有者",
                    defer_session_purge=True,
                    purge_user_ids_out=purge_ids,
                )
            await write_identity_audit(
                self.db,
                event_type="member_bind",
                source="platform",
                operator_user_id=self.auth.user.id,
                tenant_id=tenant_id,
                member_id=member.id,
                user_id=data.user_id,
                reason=data.reason,
            )
            owner = await get_current_owner_row(self.db, tenant_id)
            out = MemberOutSchema.model_validate(member)
            out.username = user.username
            out.name = user.name
            out.is_owner = bool(owner and owner.member_id == member.id)
            await self.db.commit()
        if purge_ids:
            await purge_user_sessions(redis, purge_ids)
        return out

    async def disable(self, member_id: int, redis: Redis, reason: str | None = None) -> None:
        """平台停用/冻结释放（DEC-002 入口，方案 A/B 分流）：先锁成员，核心逻辑见 disable_member_core。"""
        self._require_superadmin()
        member = await lock_member_for_update(self.db, member_id)
        if not member:
            raise CustomException(msg="成员不存在", code=RET.NOT_FOUND.code)
        target_user_id, changed = await disable_member_core(
            self.db,
            member=member,
            source="platform",
            operator_user_id=self.auth.user.id,
            reason=reason,
            allow_frozen_owner_release=True,
        )
        await self.db.commit()
        if changed:
            await purge_user_sessions(redis, {target_user_id})

    async def reinstate(self, member_id: int, reason: str, redis: Redis) -> MemberOutSchema:
        """平台受控复职兜底（DEC-002 §二 5 / 评审 T-07）：正常启用中企业重新启用原停用成员。

        必过在职单企业校验；最小权限复位——仅恢复普通企业成员，绝不恢复
        Owner/Admin/权限/历史项目任命（停用当下已剥离，复职不重建）；必填原因并审计。
        """
        self._require_superadmin()
        with cleared_tenant_context():
            # 锁序：先无锁探测取 user_id → 账号行锁 → 成员行锁（全局锁序）
            peek = (
                await self.db.execute(
                    select(BizTenantMemberModel.id, BizTenantMemberModel.user_id, BizTenantMemberModel.tenant_id).where(
                        BizTenantMemberModel.id == member_id, BizTenantMemberModel.is_deleted == False  # noqa: E712
                    )
                )
            ).mappings().first()
            if not peek:
                raise CustomException(msg="成员不存在", code=RET.NOT_FOUND.code)
            await lock_user_row(self.db, peek["user_id"])
            member = await lock_member_for_update(self.db, member_id)
            if not member or member["is_deleted"]:
                raise CustomException(msg="成员不存在", code=RET.NOT_FOUND.code)
            enterprise = await get_enterprise_status_row(self.db, member["tenant_id"])
            if not enterprise or enterprise["status"] != 1:
                raise CustomException(
                    msg="企业未处于启用状态，冻结企业请使用「补设拥有者并解冻」或先解冻",
                    code=RET.CONFLICT.code,
                    error_code=error_codes.ENTERPRISE_NOT_ACTIVE,
                )
            out = await self._reinstate_locked(member=member, source="platform", reason=reason)
            await self.db.commit()
            return out

    async def _reinstate_locked(self, *, member, source: str, reason: str | None) -> MemberOutSchema:
        """复职共用核心（成员行锁已持有）：幂等；单企业校验；仅恢复普通成员＋审计。"""
        from sqlalchemy import text

        tenant_id = member["tenant_id"]
        member_id = member["id"]
        await ensure_not_platform_account(self.db, member["user_id"], is_superuser=bool(member["user_superuser"]))
        if member["user_deleted"] or member["user_status"] != 0:
            raise CustomException(msg="绑定账号已停用，不能复职", code=RET.FORBIDDEN.code)
        changed = False
        revoked: dict | None = None
        if member["status"] != 0:
            # 复职与绑定同一校验：仍在其他企业启用中 → 409（账号行锁由调用方持有）
            conflict = (
                await self.db.execute(
                    text(
                        "SELECT m.id FROM biz_tenant_member m"
                        " WHERE m.user_id = :uid AND m.status = 0 AND m.is_deleted = FALSE AND m.id != :mid"
                        f" LIMIT 1{for_update_suffix(self.db)}"
                    ),
                    {"uid": member["user_id"], "mid": member_id},
                )
            ).mappings().first()
            if conflict:
                raise CustomException(
                    msg=SINGLE_ACTIVE_CONFLICT_MSG,
                    code=RET.CONFLICT.code,
                    error_code=error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT,
                )
            # 防御性兜底（M4）：清洗迁移前存量已停用成员可能残留的 Admin/项目任命
            revoked = await revoke_member_current_grants(self.db, tenant_id=tenant_id, member_id=member_id)
            await self.db.execute(text("UPDATE biz_tenant_member SET status = 0 WHERE id = :id AND status = 1"), {"id": member_id})
            changed = True
        if changed:
            await write_identity_audit(
                self.db,
                event_type="member_reinstate",
                source=source,
                operator_user_id=self.auth.user.id,
                tenant_id=tenant_id,
                member_id=member_id,
                user_id=member["user_id"],
                reason=reason,
                detail=revoked,
            )
        row = await MemberCRUD(self.auth, self.db).get(id=member_id)
        if changed:
            # 裸 SQL 已把 status 置 0；对象若已在 identity map 中会读到旧状态
            await self.db.refresh(row)
        out = MemberOutSchema.model_validate(row)
        user = await self.db.get(UserModel, member["user_id"])
        out.username = user.username if user else None
        out.name = user.name if user else None
        owner = await get_current_owner_row(self.db, tenant_id)
        out.is_owner = bool(owner and owner.member_id == member_id)
        return out

    async def reinstate_owner(self, tenant_id: int, data, redis: Redis) -> MemberOutSchema:
        """原子「补设拥有者并解冻」（DEC-002 防死锁闭环，仅 SUPERADMIN）。

        同一事务：校验企业冻结且无 Owner → 拟绑账号在职单企业校验 → 绑定/复用成员
        → 写入 biz_tenant_owner（补设审计）→ 企业恢复启用；任一步失败整体回滚。
        幂等：企业已启用且 Owner 即目标账号时直接返回现状。
        """
        from sqlalchemy import text

        self._require_superadmin()
        purge_ids: set[int] = set()
        with cleared_tenant_context():
            # 锁序：账号行 → 成员行 → 企业行 → Owner（与 disable_member_core 一致）
            user = await lock_user_row(self.db, data.user_id)
            if not user or user["is_deleted"]:
                raise CustomException(msg="绑定用户不存在", code=RET.NOT_FOUND.code)
            await ensure_not_platform_account(self.db, user["id"], is_superuser=bool(user["is_superuser"]))
            if user["status"] != 0:
                raise CustomException(msg="绑定账号已停用，不能成为企业拥有者", code=RET.FORBIDDEN.code)

            existing = (
                await self.db.execute(
                    text(
                        "SELECT id, status, emp_no FROM biz_tenant_member"
                        f" WHERE tenant_id = :tid AND user_id = :uid AND is_deleted = FALSE{for_update_suffix(self.db)}"
                    ),
                    {"tid": tenant_id, "uid": data.user_id},
                )
            ).mappings().first()
            if existing:
                await lock_member_for_update(self.db, existing["id"], tenant_id)
            enterprise = await get_enterprise_status_row(self.db, tenant_id, for_update=True)
            if not enterprise:
                raise CustomException(msg="企业租户不存在", code=RET.NOT_FOUND.code)
            owner = await get_current_owner_row(self.db, tenant_id, for_update=True)
            if enterprise["status"] == 1:
                if owner and existing and owner["member_id"] == existing["id"]:
                    out = MemberOutSchema.model_validate(await MemberCRUD(self.auth, self.db).get(id=existing["id"]))
                    out.username, out.name, out.is_owner = user["username"], user["name"], True
                    return out
                raise CustomException(
                    msg="企业处于启用状态且已有拥有者，无需补设",
                    code=RET.CONFLICT.code,
                    error_code=error_codes.ENTERPRISE_NOT_FROZEN,
                )
            if owner:
                raise CustomException(
                    msg="企业已有有效拥有者，请直接解冻",
                    code=RET.CONFLICT.code,
                    error_code=error_codes.OWNER_ALREADY_EXISTS,
                )

            # 在职单企业校验（账号行锁已持有，锁后当前读复查）
            conflict = (
                await self.db.execute(
                    text(
                        "SELECT m.id FROM biz_tenant_member m"
                        " WHERE m.user_id = :uid AND m.status = 0 AND m.is_deleted = FALSE"
                        f" LIMIT 1{for_update_suffix(self.db)}"
                    ),
                    {"uid": data.user_id},
                )
            ).mappings().first()
            if conflict:
                raise CustomException(
                    msg=SINGLE_ACTIVE_CONFLICT_MSG,
                    code=RET.CONFLICT.code,
                    error_code=error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT,
                )

            if existing:
                member_id = existing["id"]
                if not existing["emp_no"]:
                    backfill_emp_no = await generate_tenant_emp_no(self.db, tenant_id)
                    await self.db.execute(
                        text("UPDATE biz_tenant_member SET emp_no = :emp_no WHERE id = :id"),
                        {"emp_no": backfill_emp_no, "id": member_id},
                    )
                if existing["status"] != 0:
                    await revoke_member_current_grants(self.db, tenant_id=tenant_id, member_id=member_id)
                    await self.db.execute(text("UPDATE biz_tenant_member SET status = 0 WHERE id = :id"), {"id": member_id})
            else:
                emp_no = await generate_tenant_emp_no(self.db, tenant_id)
                try:
                    async with self.db.begin_nested():
                        member = await MemberCRUD(self.auth, self.db).create(
                            data={"tenant_id": tenant_id, "user_id": data.user_id, "emp_no": emp_no, "status": 0}
                        )
                        member_id = member.id
                except IntegrityError as exc:
                    if "uq_biz_tenant_member_active_user_guard" in str(exc):
                        raise CustomException(
                            msg=SINGLE_ACTIVE_CONFLICT_MSG,
                            code=RET.CONFLICT.code,
                            error_code=error_codes.SINGLE_ACTIVE_ENTERPRISE_CONFLICT,
                        ) from exc
                    raise

            transfer = await execute_owner_transfer(
                self.db,
                redis,
                tenant_id=tenant_id,
                target_member_id=member_id,
                operator_user_id=self.auth.user.id,
                source="platform",
                reason=f"补设拥有者并解冻：{data.reason}",
                defer_session_purge=True,
                purge_user_ids_out=purge_ids,
            )
            await self.db.execute(text("UPDATE plat_enterprise SET status = 1 WHERE id = :tid AND status = 0"), {"tid": tenant_id})
            await write_identity_audit(
                self.db,
                event_type="owner_reinstate_unfreeze",
                source="platform",
                operator_user_id=self.auth.user.id,
                tenant_id=tenant_id,
                member_id=member_id,
                user_id=data.user_id,
                reason=data.reason,
                detail={"owner_version": transfer.version},
            )
            row = await MemberCRUD(self.auth, self.db).get(id=member_id)
            if existing and row is not None:
                await self.db.refresh(row)
            out = MemberOutSchema.model_validate(row)
            out.username, out.name = user["username"], user["name"]
            out.is_owner = True
            await self.db.commit()
        if purge_ids:
            await purge_user_sessions(redis, purge_ids)
        return out

    async def transfer(self, tenant_id: int, target_member_id: int, reason: str, redis: Redis) -> OwnerTransferOutSchema:
        """平台侧移交：冻结期间仍保留处置能力；操作人不因此成为 Owner。"""
        purge_ids: set[int] = set()
        try:
            with cleared_tenant_context():
                self._require_transfer_permission()
                await EnterpriseCRUD(self.auth, self.db).get_or_404(id=tenant_id, msg="企业租户不存在")
                result = await execute_owner_transfer(
                    self.db,
                    redis,
                    tenant_id=tenant_id,
                    target_member_id=target_member_id,
                    operator_user_id=self.auth.user.id,
                    source="platform",
                    reason=reason,
                    defer_session_purge=True,
                    purge_user_ids_out=purge_ids,
                )
                await self.db.commit()
            if purge_ids:
                await purge_user_sessions(redis, purge_ids)
            return result
        except CustomException:
            # 先释放成员/Owner 行锁，再由独立短事务写失败审计。
            await self.db.rollback()
            await audit_transfer_failure(
                tenant_id=tenant_id,
                target_member_id=target_member_id,
                operator_user_id=self.auth.user.id,
                source="platform",
                reason=reason,
            )
            raise

    async def list_audit(self, tenant_id: int) -> list[PlatOwnerTransferAuditModel]:
        self._require_audit_permission()
        return await AuditCRUD(self.auth, self.db).get_list(search={"tenant_id": tenant_id}, order_by=[{"id": "desc"}])
