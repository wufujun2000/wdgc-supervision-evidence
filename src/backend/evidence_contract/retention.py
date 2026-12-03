"""D1/DEC-005 对象级留存规则（ADR-002 D-2 / DEC-003 选项 B / DEC-005 瘦身）：

铁律：
- 留存档位按**对象级**三维规则计算并绑定到单个媒体对象，严禁桶级 WORM 一刀切；
- DEC-005 明确一期不做工地监控录像机（NVR）接入，删除 MONITOR_RAW / monitor_raw 本地 90 天分支，
  保留云端有效四档：SPECIAL_SCENE、V_NODE、ACCEPTANCE、ROUTINE_P；
- 四档均禁止云端自动静默删除（auto_delete_forbidden=True）：普通 P 竣工后 3 年仍受对象级保护，
  到期必须经《影像销毁审批单》审批并留台账后方可受控处置；
- 00_非清单影像（含应急演练/综合督查/事故调查取证）强制进入 SPECIAL_SCENE，防止误降档到 3 年。
"""

from dataclasses import dataclass
from enum import StrEnum

from evidence_contract.dictionaries import (
    NON_LIST_CATEGORY_CODE,
    SPECIAL_SCENE_TAGS,
    STAGE_CODES,
    AttachTag,
    CaptureMode,
    NonListScene,
)


class RetentionClass(StrEnum):
    """对象级留存档位（四档有效云端规则，优先级从上到下，命中即定档）。"""

    SPECIAL_SCENE = "special_scene"  # 隐患闭环(_QZ/_GZ/_HW)/应急(_YJ)/督查(_JC)/事故取证/00非清单影像
    V_NODE = "v_node"  # V 类节点影像（监测预警、险情处置、暂停/停工指令等 14 条默认基线）
    ACCEPTANCE = "acceptance_stage"  # 03 验收阶段节点影像（30 条，含 P，选项 B 加保）
    ROUTINE_P = "routine_p"  # 其余普通 P 类节点照片（01 准备/02 过程中）


class ArchivePolicy(StrEnum):
    """企业档案库处置路径：永久归档 ≠ 到期受控处置。"""

    PERMANENT = "permanent"  # 企业档案库永久存储，异地双备份、每年介质迁移，禁止删除
    APPROVAL_DISPOSAL = "approval_disposal"  # 期满后经审批流程处置（销毁审批单＋签字＋台账）


@dataclass(frozen=True)
class RetentionDecision:
    """单个媒体对象的留存判定结果（上传固化时计算并持久化到对象记录）。"""

    retention_class: RetentionClass
    cloud_policy: str  # 项目云端最低留存（人读口径）
    lifecycle_plus_years: int | None  # 全生命周期＋N 年（None 表示不适用）
    post_completion_years: int | None  # 竣工后 N 年（None 表示不适用）
    auto_delete_forbidden: bool  # 云端是否禁止自动删除（四档全 True）
    worm_object_level: bool  # 是否对象级 WORM/防删保留（全部档位均为对象级，严禁桶级）
    archive_policy: ArchivePolicy
    disposition: str  # 到期处置规则（人读口径）


_DECISIONS: dict[RetentionClass, RetentionDecision] = {
    RetentionClass.SPECIAL_SCENE: RetentionDecision(
        retention_class=RetentionClass.SPECIAL_SCENE,
        cloud_policy="项目全生命周期＋竣工后5年（禁自动删除）",
        lifecycle_plus_years=5,
        post_completion_years=None,
        auto_delete_forbidden=True,
        worm_object_level=True,
        archive_policy=ArchivePolicy.PERMANENT,
        disposition="企业档案库永久存储，不得销毁（一期 SHA256 存证，区块链后置）",
    ),
    RetentionClass.V_NODE: RetentionDecision(
        retention_class=RetentionClass.V_NODE,
        cloud_policy="项目全生命周期＋竣工后5年（禁自动删除）",
        lifecycle_plus_years=5,
        post_completion_years=None,
        auto_delete_forbidden=True,
        worm_object_level=True,
        archive_policy=ArchivePolicy.PERMANENT,
        disposition="企业档案库永久存储，异地双备份、每年介质迁移，禁止删除",
    ),
    RetentionClass.ACCEPTANCE: RetentionDecision(
        retention_class=RetentionClass.ACCEPTANCE,
        cloud_policy="项目全生命周期＋竣工后5年（禁自动删除，选项B加保）",
        lifecycle_plus_years=5,
        post_completion_years=None,
        auto_delete_forbidden=True,
        worm_object_level=True,
        archive_policy=ArchivePolicy.APPROVAL_DISPOSAL,
        disposition="禁止自动静默删除；期满5年后方可按审批流程处置（不得在3年节点销毁）",
    ),
    RetentionClass.ROUTINE_P: RetentionDecision(
        retention_class=RetentionClass.ROUTINE_P,
        cloud_policy="竣工后3年（禁自动删除）",
        lifecycle_plus_years=None,
        post_completion_years=3,
        auto_delete_forbidden=True,
        worm_object_level=True,  # 对象级保留至到期，到期经审批释放后脱敏处置
        archive_policy=ArchivePolicy.APPROVAL_DISPOSAL,
        disposition="禁止自动静默删除；期满3年须提交《影像销毁审批单》经技术负责人签字并登记台账后方可受控脱敏处置",
    ),
}


def resolve_retention(
    *,
    capture_mode: CaptureMode,
    stage_code: str,
    tags: frozenset[AttachTag] | set[AttachTag] = frozenset(),
    accident_forensic: bool = False,
    category_code: str | None = None,
    nonlist_scene: NonListScene | None = None,
) -> RetentionDecision:
    """三维规则定档（对象级，四档有效）：特殊场景/00非清单 > V 类 > 03 验收 > 普通 P。

    - ``tags``：该媒体对象携带的附加标识（_QZ/_GZ/_HW/_YJ/_JC 命中特殊场景档）；
    - ``accident_forensic``：事故调查取证影像（无附加标识也命中特殊场景档）；
    - ``category_code`` / ``nonlist_scene``：00_非清单影像强制入特殊场景档，防误降档至 3 年。
    """
    if stage_code not in STAGE_CODES:
        raise ValueError(f"非法施工阶段编码（仅允许 {'/'.join(STAGE_CODES)}）: {stage_code!r}")
    if (
        accident_forensic
        or category_code == NON_LIST_CATEGORY_CODE
        or nonlist_scene is not None
        or SPECIAL_SCENE_TAGS.intersection(tags)
    ):
        return _DECISIONS[RetentionClass.SPECIAL_SCENE]
    if capture_mode is CaptureMode.VIDEO_PLUS_PHOTO:
        return _DECISIONS[RetentionClass.V_NODE]
    if stage_code == "03":
        return _DECISIONS[RetentionClass.ACCEPTANCE]
    return _DECISIONS[RetentionClass.ROUTINE_P]
