#!/usr/bin/env python3
"""B6 契约生成器：由 evidence_contract 结构化 SSOT 生成 PRD 第 6 章可嵌入契约 Markdown。

铁律（DEC-001 防断层铁律 6 / DEC-005 重建）：PRD 第 6 章数据与存储契约严禁手写，必须由本生成物
受控嵌入；字典/字段/命名/留存任何变更只改 `src/backend/evidence_contract/`，
然后重跑本生成器。同源校验（tests/test_prd_contract_generator.py）保证
生成物与 SSOT 零漂移：生成物中嵌入契约版本号与 SSOT 指纹，重复运行零 diff。

用法：
    python scripts/generate_prd_ch6_contract.py            # 生成/覆盖 docs/07-contracts/prd-v3-ch6-evidence-contract.md
    python scripts/generate_prd_ch6_contract.py --check    # 只校验：生成物与 SSOT 不一致时退出码 1（CI/测试用）
"""

import hashlib
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src" / "backend"))

from evidence_contract import (  # noqa: E402
    ANY_NODE_CODE_PATTERN,
    CATEGORY_CODES,
    CONTRACT_VERSION,
    DOC_NO_PATTERN,
    EXT_NODE_CODE_PATTERN,
    FIELD_DICTIONARY,
    NODE_CODE_PATTERN,
    PROJECT_CODE_PATTERN,
    SHOT_TIME_SEGMENT_PATTERN,
    STAGE_NAMES,
    TOP_INDEX_DIR,
    AttachTag,
    CaptureMode,
    DutyRole,
    MediaKind,
    NonListScene,
    build_media_filename,
    build_media_relpath,
    build_nonlist_relpath,
    build_paper_filename,
    resolve_retention,
)
from evidence_contract.dictionaries import (  # noqa: E402
    CATEGORY_DIRS,
    MEDIA_EXTENSIONS,
    NON_LIST_DIR,
    SPECIAL_SCENE_TAGS,
    STAGE_DIRS,
    T00_NODE_CODE,
)
from evidence_contract.fields import FIELD_GROUP_SIZES, FieldGroup  # noqa: E402
from evidence_contract.retention import RetentionClass, RetentionDecision  # noqa: E402

OUTPUT_PATH = REPO_ROOT / "docs" / "07-contracts" / "prd-v3-ch6-evidence-contract.md"

_GROUP_TITLES: dict[FieldGroup, str] = {
    FieldGroup.CORE_REQUIRED: "必填核心字段（B001~B011，11 项）",
    FieldGroup.BUSINESS_OPTIONAL: "业务选填字段（B101~B106，6 项）",
    FieldGroup.AI_RESERVED: "AI 智能扩展字段（B201~B203，3 项，一期预留可空不实现）",
    FieldGroup.ATTESTATION_SYSTEM: "存证校验字段（B301~B304，4 项，系统自动生成）",
}

_RETENTION_CLASS_TITLES: dict[RetentionClass, str] = {
    RetentionClass.SPECIAL_SCENE: "隐患闭环(_QZ/_GZ/_HW)/应急(_YJ)/督查(_JC)/事故取证/00非清单影像",
    RetentionClass.V_NODE: "V 类节点影像（默认 14 条基线：监测预警、险情处置、暂停/停工指令）",
    RetentionClass.ACCEPTANCE: "03 验收阶段节点影像（30 条，含 P，选项 B 加保）",
    RetentionClass.ROUTINE_P: "其余普通 P 类节点照片（01 准备/02 过程中）",
}


def _retention_samples() -> dict[RetentionClass, RetentionDecision]:
    """四档有效云端留存实算样本：生成物表格与指纹共用同一来源，避免手填口径。"""
    return {
        RetentionClass.SPECIAL_SCENE: resolve_retention(
            capture_mode=CaptureMode.PHOTO_ONLY, stage_code="02", tags={AttachTag.RECTIFY_BEFORE}
        ),
        RetentionClass.V_NODE: resolve_retention(capture_mode=CaptureMode.VIDEO_PLUS_PHOTO, stage_code="02"),
        RetentionClass.ACCEPTANCE: resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code="03"),
        RetentionClass.ROUTINE_P: resolve_retention(capture_mode=CaptureMode.PHOTO_ONLY, stage_code="02"),
    }


def contract_payload() -> dict:
    """指纹载荷（可测试单点）：字典＋履职角色＋字段集＋正则＋四档留存实算结果。"""
    return {
        "version": CONTRACT_VERSION,
        "categories": dict(CATEGORY_CODES),
        "stages": dict(STAGE_NAMES),
        "capture_modes": [str(mode) for mode in CaptureMode],
        "duty_roles": [str(role) for role in DutyRole],
        "media_kinds": {str(kind): list(MEDIA_EXTENSIONS[kind]) for kind in MediaKind},
        "attach_tags": [str(tag) for tag in AttachTag],
        "special_scene_tags": sorted(str(tag) for tag in SPECIAL_SCENE_TAGS),
        "non_list_dir": NON_LIST_DIR,
        "non_list_scenes": [str(scene) for scene in NonListScene],
        "top_index_dir": TOP_INDEX_DIR,
        "category_dirs": dict(CATEGORY_DIRS),
        "stage_dirs": dict(STAGE_DIRS),
        "t00": T00_NODE_CODE,
        "project_code_regex": PROJECT_CODE_PATTERN.pattern,
        "doc_no_regex": DOC_NO_PATTERN.pattern,
        "shot_time_segment_regex": SHOT_TIME_SEGMENT_PATTERN.pattern,
        "node_code_regex": NODE_CODE_PATTERN.pattern,
        "ext_node_code_regex": EXT_NODE_CODE_PATTERN.pattern,
        "any_node_code_regex": ANY_NODE_CODE_PATTERN.pattern,
        "retention_decisions": {str(cls): asdict(decision) for cls, decision in _retention_samples().items()},
        "group_sizes": {str(group): size for group, size in FIELD_GROUP_SIZES.items()},
        "fields": [asdict(field) for field in FIELD_DICTIONARY],
    }


def contract_fingerprint() -> str:
    """SSOT 指纹：字典＋字段集＋正则＋留存实算结果的规范化 JSON SHA256（任何契约漂移都会改变指纹）。"""
    canonical = json.dumps(contract_payload(), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _field_tables() -> list[str]:
    lines: list[str] = []
    for group, title in _GROUP_TITLES.items():
        lines.append(f"### {title}\n")
        lines.append("| 编码 | 字段 | 类型 | 必填 | 一期 | 格式与校验规则 | 业务口径 |")
        lines.append("| :--- | :--- | :--- | :---: | :---: | :--- | :--- |")
        for field in FIELD_DICTIONARY:
            if field.group is not group:
                continue
            required = "是" if field.required else "否"
            phase1 = "生效" if field.phase1 else "预留"
            lines.append(
                f"| `{field.code}` | {field.name} | {field.dtype} | {required} | {phase1} | {field.format_rule} | {field.description} |"
            )
        lines.append("")
    return lines


def _retention_table() -> list[str]:
    lines = [
        "| 影像分类（定档优先级从上到下） | 云端最低留存 | 禁止自动删除 | WORM | 企业档案库与到期处置 |",
        "| :--- | :--- | :---: | :--- | :--- |",
    ]
    samples = _retention_samples()
    for retention_class, title in _RETENTION_CLASS_TITLES.items():
        decision = samples[retention_class]
        worm = "对象级保留"
        auto_delete = "是" if decision.auto_delete_forbidden else "否"
        lines.append(f"| {title} | {decision.cloud_policy} | {auto_delete} | {worm} | {decision.disposition} |")
    return lines


def render() -> str:
    """渲染 PRD 第 6 章契约 Markdown（确定性输出：无时间戳、固定排序，重复运行零 diff）。"""
    shot_at = datetime(2026, 12, 1, 2, 30, 0, 123000, tzinfo=UTC)  # Asia/Shanghai 2026-12-01 10:30:00.123
    sample_project = "PRJ-2026-A1B2C3D4"
    example_v = build_media_filename(
        project_code=sample_project,
        category_code="01",
        stage_code="02",
        node_code="A-1-9",
        capture_mode=CaptureMode.VIDEO_PLUS_PHOTO,
        shot_at=shot_at,
        media=MediaKind.VIDEO,
        tag=AttachTag.EMERGENCY,
        seq=1,
    )
    example_p_path = build_media_relpath(
        project_code=sample_project,
        category_code="01",
        stage_code="03",
        node_code="A-1-13",
        capture_mode=CaptureMode.PHOTO_ONLY,
        shot_at=shot_at,
        media=MediaKind.PHOTO,
    )
    example_p_hazard_video = build_media_filename(
        project_code=sample_project,
        category_code="01",
        stage_code="02",
        node_code="A-1-10",
        capture_mode=CaptureMode.PHOTO_ONLY,
        shot_at=shot_at,
        media=MediaKind.VIDEO,
        tag=AttachTag.RECTIFY_BEFORE,
    )
    example_paper = build_paper_filename(
        project_code=sample_project,
        category_code="01",
        stage_code="02",
        node_code="A-1-9",
        doc_no="A.0.6-2026-0118",
    )
    example_nonlist = build_nonlist_relpath(
        project_code=sample_project,
        scene=NonListScene.CROSS_CATEGORY_DRILL,
        stage_code="02",
        shot_at=shot_at,
        media=MediaKind.PHOTO,
        tag=AttachTag.EMERGENCY,
    )

    lines: list[str] = [
        "# 第 6 章 数据规范与存储契约（B6 生成物 · 禁止手改）",
        "",
        "> **本文件由 B6 契约生成器 `scripts/generate_prd_ch6_contract.py` 从结构化 SSOT",
        "> （`src/backend/evidence_contract/`，ADR-002 / DEC-004 / DEC-005）自动生成，严禁手工修改；",
        "> 任何契约变更必须修改 SSOT 后重新生成，否则同源校验测试失败。**",
        "",
        f"- 契约版本：`{CONTRACT_VERSION}`",
        f"- SSOT 指纹（SHA256）：`{contract_fingerprint()}`",
        "",
        "## 6.1 编码字典",
        "",
        "### 危大工程类别（B002）",
        "",
        "| 编码 | 类别 | 目录名 |",
        "| :---: | :--- | :--- |",
    ]
    for code, name in CATEGORY_CODES.items():
        lines.append(f"| `{code}` | {name} | `{CATEGORY_DIRS[str(code)]}` |")
    lines += [
        f"| `00` | 通用/非清单影像（仅限跨类别应急演练、综合督查、事故调查取证） | `{NON_LIST_DIR}` |",
        "",
        "阶段编码（B003）：`01` 施工准备阶段、`02` 施工过程中、`03` 验收阶段；"
        "阶段列仅标注条目所属阶段属性，**系统严禁对同分册序号施加阶段单调递增校验**"
        "（A-4 吊篮/卸料平台按「安装→验收→使用→拆除」编排，过程中条目穿插在验收条目之后为合法）。",
        "",
        "### 采集形态（B005）、最低履职角色（`min_duty_role`）与介质（B006）",
        "",
        "- `V`＝视频＋照片（关键过程片段录制，照片 4 张锚定视频起止）；`P`＝仅照片（不少于 2 张：全景 1＋关键细部 1）。",
        "- **V/P 只决定默认媒体要求与留存档位，二者均计入采集完整度分母**；常规 P 节点限照片，"
        "当场标记隐患/险情/应急/事故（`_QZ`/`_GZ`/`_HW`/`_YJ`/`_JC` 或事故调查）时**解锁视频（`.MP4`）上传**，系统只存储后台手标值，不从文字推导。",
        "- 最低履职角色 `min_duty_role`（`SA` 监理员 / `SP` 专监 / `SZ` 总监）由平台/租户后台手标，"
        "向下兼容（`SZ >= SP >= SA`），`SP` 同时受所绑危大类别约束。",
        "- 介质目录三段式：`photo/`（`.JPG`）、`video/`（`.MP4`）、`paper/`（一期**小程序现场相机翻拍照片 `.JPG`** 为主，同时兼容 `.pdf` 扫描件）。",
        "",
        "### 附加标识（文件名可选第七段，一期每媒体至多 1 个）",
        "",
        "| 标识 | 含义 | 标识 | 含义 |",
        "| :---: | :--- | :---: | :--- |",
        "| `_QZ` | 整改前（隐患闭环三段） | `_LZ` | 论证 |",
        "| `_GZ` | 整改中 | `_YJ` | 应急（险情处置沿用所属监测节点编号＋本标识） |",
        "| `_HW` | 整改完成 | `_JC` | 督查 |",
        "",
        "## 6.2 节点身份与编号（D-1）",
        "",
        "- 业务编号：平台标准节点 `A-册-序`（册 1~11、序 1~999，均不补零，如 `A-4-11`）；"
        "租户扩展节点 `A-册-E序`（如 `A-4-E1`，E 命名空间与平台序号隔离，基线升级不撞号）；"
        f"非清单影像保留字 `{T00_NODE_CODE}`（不是基线节点行）。",
        "- 唯一性：标准节点在基线版本内 `(version_id, node_code)` 唯一；扩展节点在租户内 `(tenant_id, node_code)` 唯一。",
        "- 内部主键：系统自增 ID＋全局 UUID（沿用统一模型基类）；**旧 node_uid/legacy/subcategory 体系整体废止**。",
        "- 校验正则（直接取自 SSOT 编译正则 `.pattern`）："
        f"项目编码 `{PROJECT_CODE_PATTERN.pattern}`、单据编号 `{DOC_NO_PATTERN.pattern}`、"
        f"标准节点 `{NODE_CODE_PATTERN.pattern}`、租户扩展 `{EXT_NODE_CODE_PATTERN.pattern}`、"
        f"含非清单保留字 `{ANY_NODE_CODE_PATTERN.pattern}`；"
        "B002 与 B004 同构（册号↔类别码一致，`T-00` 只能配 `00`）。",
        "",
        "## 6.3 标准化元数据字段集（D-4，24 字段）",
        "",
        "时间口径：`B007` 拍摄时间与 `B302` 平台存证时间均以 **UTC 毫秒** 存储（对入参带微秒的时间截断归一到毫秒，"
        "不因 `datetime.now(UTC)` 含微秒拒收）；单调时钟仅作端侧漂移检测，不进元数据。"
        "一期 `B301` 计算 SHA256 落库并预留上链槽位（`chain_tx_hash`，可空），不接区块链；`B201~B203` 预留可空，一期不实现。",
        "",
        *_field_tables(),
        "## 6.4 文件与目录命名契约（D-5）",
        "",
        "### 命名公式",
        "",
        "- 影像文件：`项目编码_危大类_阶段_节点编号_采集形态_拍摄毫秒时间[-防撞序号][_附加标识].后缀`",
        f"  - 拍摄时间：`yyyyMMddHHmmssSSS`（17 位 Asia/Shanghai 本地时毫秒，支持可选 `-NN` 连拍防撞序号，正则 `{SHOT_TIME_SEGMENT_PATTERN.pattern}`）；",
        "  - 后缀：`.JPG` / `.MP4`（大写）；禁中文、空格与特殊符号（白名单 `[A-Za-z0-9.-]`，禁止路径分隔符、`..` 与相对路径段）。",
        "- 纸质单据：`项目编码_危大类_阶段_节点编号_单据编号[-防撞序号].{JPG|pdf}`（一期小程序现场相机翻拍默认 `.JPG`，单据编号允许 `.` 如 `A.0.6`）。",
        "- 目录：`项目编码/类别目录/阶段目录/YYYYMMDD/photo|video|paper/`。",
        f"- 非清单影像：`项目编码/{NON_LIST_DIR}/跨类别应急演练|综合督查|事故调查取证/YYYYMMDD/photo|video|paper/`"
        "（三类固定子目录替代阶段目录层级，B003 仍在文件名中表达；**不计入 215 节点采集完整度分母**）。",
        f"- 顶层归档索引：`{TOP_INDEX_DIR}/`（系统归档出证时生成，**非媒体目录、不占 B002 类别码**；"
        "99 仅为顶层排序前缀，确定性位于 00 与 01~11 之后作归档附录位——双 00 前缀裁决，见 DEC-004）。",
        "- 隐患闭环影像**不另设通用目录**：随所属节点归入对应 01~11 危大类目录，以 `_QZ/_GZ/_HW` 区分。",
        "",
        "### 生成示例（由命名函数实算，非手填）",
        "",
        f"- V 类应急视频（含连拍序号）：`{example_v}`",
        f"- P 类隐患整改前视频解锁示例：`{example_p_hazard_video}`",
        f"- 验收 P 类照片 B304 逻辑归档路径：`{example_p_path}`",
        f"- 纸质单据现场相机翻拍（含点号表号）：`{example_paper}`",
        f"- 非清单（跨类别应急演练）B304 逻辑归档路径：`{example_nonlist}`",
        "",
        "### 一致性校验（可执行）",
        "",
        "- `B002=00` ⟺ `B004=T-00` ⟺ 存储路径位于 `00_非清单影像/`；`B002=01~11` ⟺ 节点册号↔类别码一致。",
        "- 存储路径（B304）必须为 6 段业务逻辑归档相对路径：项目编码/目录/子目录/YYYYMMDD/介质/文件名，逐段核验日期与 B001~B007/B105 一致性，禁绝对路径与 `..` 越界；B304 不直接作为云端物理对象键。",
        "- 云端物理对象键由服务端另行生成为纯 ASCII 不可变键 `evidence/{tenant_id}/{project_id}/{session_uuid}{ext}`，其中 `session_uuid` 是上传会话 UUID、不是 B011 影像全局 GUID；业务表须保存 B304 与内部物理键映射，合规证据包导出须严格按 B304 六段目录组织（见 ADR-004）。",
        "",
        "## 6.5 对象级留存与 WORM（D-2，DEC-003 选项 B ＋ DEC-005 瘦身四档）",
        "",
        "定档三维规则（**对象级**，四档全禁自动静默删除；优先级：特殊场景/00非清单 > V 类 > 03 验收 > 普通 P；严禁桶级 WORM 一刀切）：",
        "",
        *_retention_table(),
        "",
        "注：依据 DEC-005，一期不做工地 NVR/摄像头直连，已删除 `monitor_raw` 本地 90 天循环分支；企业归档（永久）与到期受控处置（《影像销毁审批单》＋签字＋台账）均严禁自动静默删除。",
        "",
        "## 6.6 节点库治理（D-6，方案甲）",
        "",
        "- **平台基线版本化快照**：平台 **SUPERADMIN 及获授权 SYSADMIN** 维护全局标准基线（草稿→发布→归档，含后台手标 `V/P` 与 `min_duty_role`），发布后冻结；升级＝新建版本，严禁静默改写已发布基线。",
        "- **租户继承＝按版本引用**：项目经 `biz_project_baseline_lock` 锁定基线版本（每项目一条生效，换版留痕）；"
        "项目按工点部位从「锁定版本启用节点 ∪ 本租户启用扩展」选加实例化至 `biz_project_node`。",
        "- **租户扩展**：`A-册-E序`，租户自维护、自标 `V/P` 与 `min_duty_role`，平台不审核（与「系统不推导」一致）；"
        "扩展记录创建时对照的基线版本（`base_version_id`）供升级差异比对与追溯。",
        "- **升级下发**：已锁项目保持旧版不受影响；新项目或租户显式换锁使用新版；历史证据经锁定记录可精确回溯当时节点快照。",
        "",
        "## 6.7 一期 MVP 裁剪边界（DEC-001 / DEC-005）",
        "",
        "| 源文假设 | 一期处理 |",
        "| :--- | :--- |",
        "| 区块链上链 | 算 SHA256 存证（B301）＋预留上链槽位，不上链 |",
        "| 五方参建账号与电子签章 | 不设外部账号，不做线上电子签章 |",
        "| 政府智慧住建接口 | 三期 |",
        "| AI 识别（B201~B203） | 字段预留可空，不实现 |",
        "| 工地监控/NVR/设备入库 | 一期不接入（已删除 `monitor_raw` 分支） |",
        "| 逐级线上审核/打回重拍 | 一期不做审批流（极简四态提交即闭环＋总监批注） |",
        "| 无人机/热成像/边缘设备 | 小程序原生相机强制实拍（禁相册选图）为主 |",
        "| EXIF 秒级时间 | 服务端 UTC 毫秒＋端侧单调时钟漂移检测 |",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    content = render()
    if "--check" in sys.argv:
        if not OUTPUT_PATH.exists():
            print(f"生成物不存在: {OUTPUT_PATH}", file=sys.stderr)
            return 1
        existing = OUTPUT_PATH.read_text(encoding="utf-8")
        if existing != content:
            print(f"生成物与 SSOT 漂移: {OUTPUT_PATH}（请重跑生成器）", file=sys.stderr)
            return 1
        print(f"生成物与 SSOT 一致: {OUTPUT_PATH}")
        return 0
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(content, encoding="utf-8")
    print(f"已生成: {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
