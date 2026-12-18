"""D1/DEC-005 拍板字段集（ADR-002 D-4 / DEC-005）：11 必填＋6 选填＋3 AI 预留＋4 系统存证，共 24 字段。

本模块是 B001~B304 字段语义的机器可读唯一定义；`schemas.MediaEvidenceMeta`
（pydantic 校验）与 B6 生成物（PRD 第 6 章字段表）均由本字典派生并做同源一致性校验。
"""

from dataclasses import dataclass
from enum import StrEnum


class FieldGroup(StrEnum):
    CORE_REQUIRED = "core_required"  # 必填核心字段 B001~B011
    BUSINESS_OPTIONAL = "business_optional"  # 业务选填字段 B101~B106
    AI_RESERVED = "ai_reserved"  # AI 智能扩展字段 B201~B203（一期预留可空，不实现）
    ATTESTATION_SYSTEM = "attestation_system"  # 存证校验字段 B301~B304（系统自动生成）


@dataclass(frozen=True)
class FieldDef:
    """单个标准化元数据字段的契约定义。"""

    code: str  # 字段编码 Bxxx
    name: str  # 中文名
    group: FieldGroup
    dtype: str  # 逻辑类型：string / datetime_ms / decimal / enum / guid / sha256
    required: bool  # 一期是否必填（AI 预留与系统字段由系统保证，采集端不填）
    format_rule: str  # 格式与校验规则（人读＋生成物展示）
    description: str  # 业务含义与口径
    phase1: bool = True  # 一期是否生效（False=预留槽位，一期不实现）


FIELD_DICTIONARY: tuple[FieldDef, ...] = (
    # ── 必填核心字段（11）──────────────────────────────────────────────
    FieldDef("B001", "项目唯一编码", FieldGroup.CORE_REQUIRED, "string", True,
             "全国通用唯一编码，系统自动生成（如 PRJ-2026-A1B2C3D4；兼容历史 TJ-YYYY-NNNN），3-32 位大写字母/数字/连字符",
             "项目全周期唯一标识，建后锁定不可改，用作命名与对象存储路径第一段。"),
    FieldDef("B002", "危大类编码", FieldGroup.CORE_REQUIRED, "string", True,
             "取值 01~11 或 00；可归属单一类别的影像（含该类隐患/应急）一律填所属 01~11，"
             "00 仅限跨类别非清单影像", "危大工程类别码，与节点编号册号一一对应。"),
    FieldDef("B003", "施工阶段编码", FieldGroup.CORE_REQUIRED, "string", True,
             "取值 01/02/03（施工准备阶段/施工过程中/验收阶段）；非清单影像按事件发生时点填",
             "阶段仅作属性标注，系统严禁对同册序号施加阶段单调递增校验（A-4 跨阶段行序合法）。"),
    FieldDef("B004", "采集节点编号", FieldGroup.CORE_REQUIRED, "string", True,
             "平台标准节点 A-册-序；租户扩展节点 A-册-E序；非清单影像 T-00",
             "节点业务身份；内部主键为系统自增 ID＋UUID，旧 node_uid/legacy/subcategory 体系废止。"),
    FieldDef("B005", "采集形态", FieldGroup.CORE_REQUIRED, "enum", True,
             "取值 V（视频＋照片）/ P（仅照片），以后台手标为准，系统不从文字推导；"
             "常规 P 类节点限照片，标记隐患/险情/应急/事故(_QZ/_GZ/_HW/_YJ/_JC)时解锁视频(.MP4)",
             "决定默认媒体要求与留存档位，V/P 均计入采集完整度分母。"),
    FieldDef("B006", "介质类型", FieldGroup.CORE_REQUIRED, "enum", True,
             "取值 photo(.JPG)/video(.MP4)/paper(.JPG 相机翻拍为主，兼容 .pdf)",
             "影像文件与纸质单据照片/扫描件的介质归类，与目录三段式一致。"),
    FieldDef("B007", "拍摄时间", FieldGroup.CORE_REQUIRED, "datetime_ms", True,
             "UTC 毫秒级时间戳（入库规范化至毫秒精度，不因微秒非整千拒收）；系统服务端强制毫秒",
             "采集端声明的拍摄时刻；单调时钟仅作端侧漂移检测不进元数据；可信固化以 B302 平台存证时间为准。"),
    FieldDef("B008", "拍摄人员工号", FieldGroup.CORE_REQUIRED, "string", True,
             "企业内工号（biz_tenant_member.emp_no，系统自动生成、不可手改、离职永不复用）",
             "拍摄人身份，永久锚定历史履职归属。"),
    FieldDef("B009", "关联纸质单据编号", FieldGroup.CORE_REQUIRED, "string", True,
             "多个单据编号以英文逗号分隔，允许字母/数字/连字符及点号 .（如 A.0.3、A.0.6）；无关联时置空串",
             "与 paper/ 目录相机翻拍照片及法定表号单据关联。"),
    FieldDef("B010", "核心风险简述", FieldGroup.CORE_REQUIRED, "string", True,
             "1~256 字（兼容 215 标准节点原文 25~80 字风险描述及扩展短标题）",
             "该媒体对应的核心风险/工序简述。"),
    FieldDef("B011", "影像全局 GUID", FieldGroup.CORE_REQUIRED, "guid", True,
             "UUID（全局唯一，上传前由采集端生成）", "影像对象全局身份，跨端去重与追溯锚点。"),
    # ── 业务选填字段（6）──────────────────────────────────────────────
    FieldDef("B101", "GPS 坐标", FieldGroup.BUSINESS_OPTIONAL, "string", False,
             "格式 lat,lon（WGS84，十进制度数）", "拍摄位置；室内/地下等无信号场景可空。"),
    FieldDef("B102", "BIM 构件编码", FieldGroup.BUSINESS_OPTIONAL, "string", False,
             "项目 BIM 模型构件编码", "影像与 BIM 构件挂接（一期仅存值，不做模型联动）。"),
    FieldDef("B103", "现场部位描述", FieldGroup.BUSINESS_OPTIONAL, "string", False,
             "自由文本", "如「1#基坑东侧」。"),
    FieldDef("B104", "影像补充说明", FieldGroup.BUSINESS_OPTIONAL, "string", False,
             "≤50 字", "业务补充说明。"),
    FieldDef("B105", "整改闭环标识", FieldGroup.BUSINESS_OPTIONAL, "enum", False,
             "取值 QZ（整改前）/GZ（整改中）/HW（整改完成）/无/空；与文件名附加标识一致",
             "隐患整改三段标识；带 QZ/GZ/HW 的影像随节点流转并按特殊场景档永久留存。"),
    FieldDef("B106", "监管督查编号", FieldGroup.BUSINESS_OPTIONAL, "string", False,
             "监管督查任务/文书编号或应急/事故文号", "督查(_JC)/应急(_YJ)/事故调查影像与监管及事件编号关联。"),
    # ── AI 智能扩展字段（3，一期预留可空，不实现）─────────────────────
    FieldDef("B201", "AI 风险识别标签", FieldGroup.AI_RESERVED, "string", False,
             "预留可空槽位", "一期不实现 AI 识别（YOLO 后置），仅预留字段。", phase1=False),
    FieldDef("B202", "AI 置信度", FieldGroup.AI_RESERVED, "decimal", False,
             "0~1 小数，预留可空槽位", "一期不实现，仅预留字段。", phase1=False),
    FieldDef("B203", "识别截图关联 ID", FieldGroup.AI_RESERVED, "string", False,
             "预留可空槽位", "一期不实现，仅预留字段。", phase1=False),
    # ── 存证校验字段（4，系统自动生成）────────────────────────────────
    FieldDef("B301", "原始文件 SHA256", FieldGroup.ATTESTATION_SYSTEM, "sha256", True,
             "64 位小写十六进制；一期计算 SHA256 落库并预留上链槽位（chain_tx_hash），不接区块链",
             "原始文件完整性摘要，上传固化时由服务端复算核验。"),
    FieldDef("B302", "平台存证时间戳", FieldGroup.ATTESTATION_SYSTEM, "datetime_ms", True,
             "UTC 毫秒级（服务端接收固化时刻，规范化至毫秒精度）", "平台权威存证时间；与 B007 共同支撑防篡改核验。"),
    FieldDef("B303", "上传操作人工号", FieldGroup.ATTESTATION_SYSTEM, "string", True,
             "企业内工号（biz_tenant_member.emp_no）", "实际上传操作人（可与 B008 拍摄人不同）。"),
    FieldDef("B304", "原始文件存储路径", FieldGroup.ATTESTATION_SYSTEM, "string", True,
             "6 段业务逻辑归档相对路径，须与 B001~B007/命名公式完全一致；不直接作为云端物理对象键",
             "业务检索与证据包导出的逻辑定位；云端物理对象键由服务端另行生成并保存内部映射。"),
)

FIELD_GROUPS: dict[FieldGroup, tuple[FieldDef, ...]] = {
    group: tuple(field for field in FIELD_DICTIONARY if field.group is group) for group in FieldGroup
}

# 分组规模红线（同源校验锚点）：11＋6＋3＋4＝24，任何增删字段必须先改 ADR/DEC 再改这里。
FIELD_GROUP_SIZES: dict[FieldGroup, int] = {
    FieldGroup.CORE_REQUIRED: 11,
    FieldGroup.BUSINESS_OPTIONAL: 6,
    FieldGroup.AI_RESERVED: 3,
    FieldGroup.ATTESTATION_SYSTEM: 4,
}
