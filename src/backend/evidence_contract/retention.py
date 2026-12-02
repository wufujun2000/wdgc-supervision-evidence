"""D1 拍板对象级留存规则（ADR-002 D-2）：V/P＋03 验收＋特殊场景三维判定。

铁律（DEC-003 §一，项目负责人 2026-12-01 选项 B 拍板）：
- 留存档位按**对象级**三维规则计算并绑定到单个媒体对象，严禁桶级 WORM 一刀切
  （否则普通 P 照片到期无法合规销毁）；
- 全部 30 条 03 验收阶段节点影像（含 P）云端强制「项目全生命周期＋竣工后 5 年」；
- 企业归档（永久）与到期受控处置（审批＋台账）是两种不同处置路径，按档位区分。
"""

from dataclasses import dataclass
from enum import StrEnum

from evidence_contract.dictionaries import SPECIAL_SCENE_TAGS, STAGE_CODES, AttachTag, CaptureMode


class RetentionClass(StrEnum):
    """对象级留存档位（优先级从上到下，命中即定档）。"""

    SPECIAL_SCENE = "special_scene"  # 隐患闭环(_QZ/_GZ/_HW)/应急(_YJ)/督查(_JC)/事故取证
    V_NODE = "v_node"  # V 类节点影像（监测预警、险情处置、暂停/停工指令等 14 条默认基线）
    ACCEPTANCE = "acceptance_stage"  # 03 验收阶段节点影像（30 条，含 P，选项 B 加保）
    ROUTINE_P = "routine_p"  # 其余普通 P 类节点照片（01 准备/02 过程中）
    MONITOR_RAW = "monitor_raw"  # 定点监控原始连续视频（本地 90 天循环覆盖）


class ArchivePolicy(StrEnum):
    """企业档案库处置路径：永久归档 ≠ 到期受控处置。"""

    PERMANENT = "permanent"  # 企业档案库永久存储，异地双备份、每年介质迁移，禁止删除
    APPROVAL_DISPOSAL = "approval_disposal"  # 期满后经审批流程处置（销毁审批单＋签字＋台账）
    LOCAL_CYCLE = "local_cycle"  # 仅本地循环留存，到期自动覆盖（涉险情/事故先拷云端升档）


@dataclass(frozen=True)
class RetentionDecision:
    """单个媒体对象的留存判定结果（上传固化时计算并持久化到对象记录）。"""

    retention_class: RetentionClass
    cloud_policy: str  # 项目云端最低留存（人读口径）
    lifecycle_plus_years: int | None  # 全生命周期＋N 年（None 表示不适用）
    post_completion_years: int | None  # 竣工后 N 年（None 表示不适用）
    auto_delete_forbidden: bool  # 云端是否禁止自动删除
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
        disposition="期满5年后方可按审批流程处置（不得在3年节点销毁）",
    ),
    RetentionClass.ROUTINE_P: RetentionDecision(
        retention_class=RetentionClass.ROUTINE_P,
        cloud_policy="竣工后3年",
        lifecycle_plus_years=None,
        post_completion_years=3,
        auto_delete_forbidden=False,
        worm_object_level=True,  # 对象级保留至到期，到期经审批释放后脱敏删除
        archive_policy=ArchivePolicy.APPROVAL_DISPOSAL,
        disposition="期满3年提交《影像销毁审批单》经技术负责人签字后脱敏删除，全程留台账",
    ),
    RetentionClass.MONITOR_RAW: RetentionDecision(
        retention_class=RetentionClass.MONITOR_RAW,
        cloud_policy="不入云端长存（本地90天循环覆盖）",
        lifecycle_plus_years=None,
        post_completion_years=None,
        auto_delete_forbidden=False,
        worm_object_level=False,
        archive_policy=ArchivePolicy.LOCAL_CYCLE,
        disposition="本地90天到期自动循环覆盖；涉险情、事故须先行拷贝云端并转入特殊场景/V类档",
    ),
}


def resolve_retention(
    *,
    capture_mode: CaptureMode,
    stage_code: str,
    tags: frozenset[AttachTag] | set[AttachTag] = frozenset(),
    accident_forensic: bool = False,
    monitor_raw: bool = False,
) -> RetentionDecision:
    """三维规则定档（对象级）：特殊场景标识 > V 类 > 03 验收 > 普通 P；监控原始视频单列。

    - ``tags``：该媒体对象携带的附加标识（_QZ/_GZ/_HW/_YJ/_JC 命中特殊场景档）；
    - ``accident_forensic``：事故调查取证影像（无附加标识也可命中特殊场景档）；
    - ``monitor_raw``：定点监控原始连续视频（本地 90 天循环，不入云端长存档位）。
    """
    if stage_code not in STAGE_CODES:
        raise ValueError(f"非法施工阶段编码（仅允许 {'/'.join(STAGE_CODES)}）: {stage_code!r}")
    if monitor_raw:
        return _DECISIONS[RetentionClass.MONITOR_RAW]
    if accident_forensic or SPECIAL_SCENE_TAGS.intersection(tags):
        return _DECISIONS[RetentionClass.SPECIAL_SCENE]
    if capture_mode is CaptureMode.VIDEO_PLUS_PHOTO:
        return _DECISIONS[RetentionClass.V_NODE]
    if stage_code == "03":
        return _DECISIONS[RetentionClass.ACCEPTANCE]
    return _DECISIONS[RetentionClass.ROUTINE_P]
