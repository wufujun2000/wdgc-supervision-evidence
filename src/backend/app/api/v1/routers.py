"""v1 路由总表"""

from fastapi import APIRouter

from app.modules.ai.chat.controller import ChatRouter
from app.modules.common.file.controller import FileRouter
from app.modules.generator.gencode.controller import GenRouter
from app.modules.monitor.cache.controller import CacheRouter
from app.modules.monitor.health.controller import HealthRouter
from app.modules.monitor.online.controller import OnlineRouter
from app.modules.monitor.server.controller import ServerRouter
from app.modules.mp.evidence.controller import EvidenceUploadRouter
from app.modules.mp.evidence.media_controller import EvidenceMediaRouter
from app.modules.ops.dbconsole.controller import DbConsoleRouter
from app.modules.ops.ssh.controller import SshRouter
from app.modules.platform.enterprise.controller import EnterpriseRouter
from app.modules.platform.node_library.controller import NodeLibraryRouter
from app.modules.platform.user_admin.controller import PlatformUserAdminRouter
from app.modules.system.auth.controller import AuthRouter
from app.modules.system.dept.controller import DeptRouter
from app.modules.system.dict.controller import DictRouter
from app.modules.system.log.controller import LogRouter
from app.modules.system.menu.controller import MenuRouter
from app.modules.system.notice.controller import NoticeRouter
from app.modules.system.params.controller import ParamsRouter
from app.modules.system.position.controller import PositionRouter
from app.modules.system.role.controller import RoleRouter
from app.modules.system.ticket.controller import TicketRouter
from app.modules.system.user.controller import UserRouter
from app.modules.system.versions.controller import VersionRouter
from app.modules.task.cronjob.job.controller import CronJobRouter
from app.modules.task.cronjob.node.controller import CronJobNodeRouter
from app.modules.task.storage.browse.controller import StorageBrowseRouter
from app.modules.task.storage.node.controller import StorageNodeRouter
from app.modules.task.storage.transfer.controller import StorageTransferRouter
from app.modules.task.storage.workflow.controller import StorageWorkflowRouter
from app.modules.tenant.compliance.controller import TenantComplianceRouter
from app.modules.tenant.evidence.controller import TenantEvidenceRouter
from app.modules.tenant.member.controller import TenantMemberRouter
from app.modules.tenant.node_ext.controller import TenantBaselineRouter
from app.modules.tenant.project.controller import TenantProjectRouter
from app.modules.tenant.project_node.controller import TenantProjectNodeRouter

# 域前缀 → 该域 controller 清单（唯一路由事实来源）
DOMAIN_CONTROLLERS: dict[str, list[APIRouter]] = {
    "/system": [
        AuthRouter,
        UserRouter,
        RoleRouter,
        MenuRouter,
        DeptRouter,
        PositionRouter,
        DictRouter,
        ParamsRouter,
        NoticeRouter,
        TicketRouter,
        VersionRouter,
        LogRouter,
    ],
    "/monitor": [
        CacheRouter,
        HealthRouter,
        OnlineRouter,
        ServerRouter,
    ],
    "/task": [
        CronJobRouter,
        CronJobNodeRouter,
        StorageBrowseRouter,
        StorageNodeRouter,
        StorageTransferRouter,
        StorageWorkflowRouter,
    ],
    "/ai": [ChatRouter],
    "/generator": [GenRouter],
    "/common": [FileRouter],
    "/mp": [EvidenceUploadRouter, EvidenceMediaRouter],
    "/ops": [SshRouter, DbConsoleRouter],
    "/tenant": [
        TenantMemberRouter,
        TenantProjectRouter,
        TenantProjectNodeRouter,
        TenantBaselineRouter,
        TenantEvidenceRouter,
        TenantComplianceRouter,
    ],
    "/platform": [EnterpriseRouter, PlatformUserAdminRouter, NodeLibraryRouter],
}

api_v1 = APIRouter()
for prefix, controllers in DOMAIN_CONTROLLERS.items():
    router = APIRouter(prefix=prefix)
    for controller in controllers:
        router.include_router(controller)
    api_v1.include_router(router)
