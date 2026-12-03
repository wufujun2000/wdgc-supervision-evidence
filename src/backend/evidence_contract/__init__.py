"""危大工程监理证据链新契约结构化单一事实来源（D1 拍板 · ADR-002 / DEC-004）。

本包是 B1 新契约的**结构化 SSOT**：字典、字段集、命名公式、对象级留存规则全部以
可执行 Python 数据结构表达，供以下三方同源消费，严禁任何一方另起手工副本：

1. 后端模型 / Schema / 服务（`app.modules.platform.node_library`、`app.modules.tenant.node_ext`）；
2. B6 契约生成器（`scripts/generate_prd_ch6_contract.py`，产出 PRD 第 6 章可嵌入 Markdown）；
3. 同源校验测试（字典 ↔ schema ↔ 生成物零漂移）。

纯度纪律：本包只允许依赖标准库与 pydantic，**严禁 import app.* 任何模块**
（app 包初始化会拉取 settings/环境变量），保证生成器与 CI 可独立、确定性运行。

依据：协同仓 DEC-001（方案甲/MVP/数据解耦）、DEC-003（215 条口径与选项 B 留存拍板）、
工程仓 `docs/03-architecture/ADR-002-evidence-contract-and-node-library.md`。
"""

from evidence_contract.dictionaries import (
    CATEGORY_BY_VOLUME,
    CATEGORY_CODES,
    CATEGORY_DIRS,
    CONTRACT_VERSION,
    DUTY_ROLE_RANK,
    NON_LIST_CATEGORY_CODE,
    NON_LIST_DIR,
    NON_LIST_SCENES,
    STAGE_CODES,
    STAGE_DIRS,
    STAGE_NAMES,
    TOP_INDEX_DIR,
    AttachTag,
    CaptureMode,
    DutyRole,
    MediaKind,
    NonListScene,
    can_role_satisfy_duty,
)
from evidence_contract.fields import FIELD_DICTIONARY, FieldDef, FieldGroup
from evidence_contract.naming import (
    ANY_NODE_CODE_PATTERN,
    DOC_NO_PATTERN,
    EXT_NODE_CODE_PATTERN,
    NODE_CODE_PATTERN,
    PROJECT_CODE_PATTERN,
    SHOT_TIME_SEGMENT_PATTERN,
    T00_NODE_CODE,
    build_media_filename,
    build_media_relpath,
    build_nonlist_relpath,
    build_paper_filename,
    build_paper_relpath,
    check_date_dir,
    check_filename_segment,
    check_media_filename,
    check_node_category_consistency,
    format_shot_time,
    is_valid_ext_node_code,
    is_valid_node_code,
    node_code_volume,
)
from evidence_contract.retention import (
    ArchivePolicy,
    RetentionClass,
    RetentionDecision,
    resolve_retention,
)
from evidence_contract.schemas import MediaEvidenceMeta

__all__ = [
    "ANY_NODE_CODE_PATTERN",
    "ArchivePolicy",
    "AttachTag",
    "CATEGORY_BY_VOLUME",
    "CATEGORY_CODES",
    "CATEGORY_DIRS",
    "CONTRACT_VERSION",
    "CaptureMode",
    "DOC_NO_PATTERN",
    "DUTY_ROLE_RANK",
    "DutyRole",
    "EXT_NODE_CODE_PATTERN",
    "FIELD_DICTIONARY",
    "FieldDef",
    "FieldGroup",
    "MediaEvidenceMeta",
    "MediaKind",
    "NODE_CODE_PATTERN",
    "NON_LIST_CATEGORY_CODE",
    "NON_LIST_DIR",
    "NON_LIST_SCENES",
    "NonListScene",
    "PROJECT_CODE_PATTERN",
    "RetentionClass",
    "RetentionDecision",
    "SHOT_TIME_SEGMENT_PATTERN",
    "STAGE_CODES",
    "STAGE_DIRS",
    "STAGE_NAMES",
    "TOP_INDEX_DIR",
    "T00_NODE_CODE",
    "build_media_filename",
    "build_media_relpath",
    "build_nonlist_relpath",
    "build_paper_filename",
    "build_paper_relpath",
    "can_role_satisfy_duty",
    "check_date_dir",
    "check_filename_segment",
    "check_media_filename",
    "check_node_category_consistency",
    "format_shot_time",
    "is_valid_ext_node_code",
    "is_valid_node_code",
    "node_code_volume",
    "resolve_retention",
]
