"""D1 拍板字典：危大类别、施工阶段、采集形态、介质、附加标识与双 00 目录（ADR-002 D-1/D-3/D-5）。

所有取值与协同仓 DEC-003 采信的课题组 11.30 源文口径一致；本模块是这些取值的
唯一可执行定义，PRD 第 6 章生成物与后端校验均从这里派生。
"""

from enum import StrEnum

# 契约版本：任何字典/字段/命名/留存规则变更必须递增，生成物携带该版本号防漂移。
CONTRACT_VERSION = "2026-12-03-dec005-v2"

# ---------------------------------------------------------------------------
# 危大工程类别（B002）：仅 01~11 与 00，不设第 12 类（DEC-003 §二.3）
# ---------------------------------------------------------------------------

NON_LIST_CATEGORY_CODE = "00"


class _Category(StrEnum):
    FOUNDATION_PIT = "01"
    FORMWORK_SUPPORT = "02"
    HOISTING_MACHINERY = "03"
    SCAFFOLD = "04"
    DEMOLITION = "05"
    UNDERGROUND_EXCAVATION = "06"
    CURTAIN_WALL = "07"
    STEEL_STRUCTURE = "08"
    MANUAL_BORED_PILE = "09"
    UNDERWATER_OPERATION = "10"
    PREFAB_CONCRETE_INSTALL = "11"


# 册号（1~11）→ 类别码：节点编号 A-册-序 的"册"与 B002 类别一一对应。
CATEGORY_BY_VOLUME: dict[int, str] = dict(enumerate(_Category, start=1))

CATEGORY_CODES: dict[str, str] = {
    _Category.FOUNDATION_PIT: "基坑工程",
    _Category.FORMWORK_SUPPORT: "模板工程及支撑体系",
    _Category.HOISTING_MACHINERY: "起重吊装及起重机械安装拆卸工程",
    _Category.SCAFFOLD: "脚手架工程",
    _Category.DEMOLITION: "拆除工程",
    _Category.UNDERGROUND_EXCAVATION: "暗挖工程",
    _Category.CURTAIN_WALL: "建筑幕墙安装工程",
    _Category.STEEL_STRUCTURE: "钢结构、网架和索膜结构安装工程",
    _Category.MANUAL_BORED_PILE: "人工挖孔桩工程",
    _Category.UNDERWATER_OPERATION: "水下作业工程",
    _Category.PREFAB_CONCRETE_INSTALL: "装配式建筑混凝土预制构件安装工程",
}

# ---------------------------------------------------------------------------
# 施工阶段（B003）：01~03（DEC-003 §三.2 术语：施工准备阶段/施工过程中/验收阶段）
# ---------------------------------------------------------------------------

STAGE_NAMES: dict[str, str] = {
    "01": "施工准备阶段",
    "02": "施工过程中",
    "03": "验收阶段",
}
STAGE_CODES: tuple[str, ...] = tuple(STAGE_NAMES)

# ---------------------------------------------------------------------------
# 采集形态（B005）与介质类型（B006）
# ---------------------------------------------------------------------------


class CaptureMode(StrEnum):
    """采集形态：只决定媒体要求与留存档位，二者都计入采集完整度分母（ADR-002 D-2）。"""

    VIDEO_PLUS_PHOTO = "V"  # 视频＋照片（关键过程片段录制，照片 4 张锚定起止）
    PHOTO_ONLY = "P"  # 仅照片（不少于 2 张：全景 1＋关键细部 1）


class MediaKind(StrEnum):
    """介质类型（B006）：目录三段式 photo/video/paper 与允许后缀的唯一映射。"""

    PHOTO = "photo"
    VIDEO = "video"
    PAPER = "paper"


MEDIA_EXTENSIONS: dict[MediaKind, tuple[str, ...]] = {
    MediaKind.PHOTO: ("JPG",),
    MediaKind.VIDEO: ("MP4",),
    # DEC-005：一期纸质单据统一小程序现场相机翻拍照片归档(.JPG)，同时兼容已扫描 .pdf 历史/外部文件
    MediaKind.PAPER: ("JPG", "pdf"),
}

# ---------------------------------------------------------------------------
# 附加标识（文件名可选第六段，一期每媒体至多 1 个；DEC-003 §二.5）
# ---------------------------------------------------------------------------


class AttachTag(StrEnum):
    RECTIFY_BEFORE = "QZ"  # 整改前（隐患闭环三段）
    RECTIFY_DURING = "GZ"  # 整改中
    RECTIFY_DONE = "HW"  # 整改完成
    EXPERT_REVIEW = "LZ"  # 论证
    EMERGENCY = "YJ"  # 应急（险情处置沿用所属监测节点编号＋本标识）
    INSPECTION = "JC"  # 督查


# 触发"特殊场景"留存档（全生命周期＋5 年＋企业永久归档）的标识集合。
SPECIAL_SCENE_TAGS: frozenset[AttachTag] = frozenset(
    {AttachTag.RECTIFY_BEFORE, AttachTag.RECTIFY_DURING, AttachTag.RECTIFY_DONE, AttachTag.EMERGENCY, AttachTag.INSPECTION}
)

# ---------------------------------------------------------------------------
# 双 00 目录裁决（ADR-002 D-3）：00_非清单影像 与 99_竣工归档总索引 不混用
# ---------------------------------------------------------------------------


class NonListScene(StrEnum):
    """00_非清单影像 下仅允许的三个固定子目录（跨类别、无法归属单一危大类的场景）。"""

    CROSS_CATEGORY_DRILL = "跨类别应急演练"
    GENERAL_INSPECTION = "综合督查"
    ACCIDENT_FORENSIC = "事故调查取证"


NON_LIST_SCENES: tuple[NonListScene, ...] = tuple(NonListScene)

# B002=00（通用/非清单影像）对应的顶级目录：与类别码 00 同构。
NON_LIST_DIR = f"{NON_LIST_CATEGORY_CODE}_非清单影像"

# 顶层归档索引目录：定名 99_竣工归档总索引。
# 99 仅为顶层目录排序前缀（确定性排在 00 与 01~11 之后，作归档附录位），不是 B002 类别码；
# 弃用 `_00_` 方案（"_" ASCII 0x5F 排在数字之后，索引会沉底且中文环境排序不稳定）。
TOP_INDEX_DIR = "99_竣工归档总索引"

# 目录名（存储布局）：类别目录 `01_基坑工程` … `11_装配式建筑混凝土预制构件安装工程`；
# 00 目录独立为 NON_LIST_DIR，不占类别目录序列。
CATEGORY_DIRS: dict[str, str] = {code: f"{code}_{name}" for code, name in CATEGORY_CODES.items()}

# 阶段目录：`01_施工准备阶段`/`02_施工过程中`/`03_验收阶段`（与 B003 同构）。
STAGE_DIRS: dict[str, str] = {code: f"{code}_{name}" for code, name in STAGE_NAMES.items()}

# ---------------------------------------------------------------------------
# 节点编号保留字（D-1）：T-00 仅用于无对应清单条目的非清单影像，不是基线节点行
# ---------------------------------------------------------------------------

T00_NODE_CODE = "T-00"


# ---------------------------------------------------------------------------
# 最低履职角色（DEC-005）：节点库手标 SA/SP/SZ，系统只校验层级兼容，绝不反向推导
# ---------------------------------------------------------------------------


class DutyRole(StrEnum):
    """节点最低履职角色：SA 监理员 < SP 专监 < SZ 总监。"""

    SA = "SA"
    SP = "SP"
    SZ = "SZ"


DUTY_ROLE_RANK: dict[DutyRole, int] = {
    DutyRole.SA: 1,
    DutyRole.SP: 2,
    DutyRole.SZ: 3,
}


def can_role_satisfy_duty(actor_role: str, min_duty_role: str) -> bool:
    """履职层级向下兼容校验（SZ >= SP >= SA）。"""
    try:
        actor = DutyRole(actor_role)
        required = DutyRole(min_duty_role)
    except ValueError:
        return False
    return DUTY_ROLE_RANK[actor] >= DUTY_ROLE_RANK[required]
