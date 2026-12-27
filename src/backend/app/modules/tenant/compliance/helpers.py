"""合规出证公共确定性工具：8 类履职标签归类、公式防注入、留存期与风险节点保底判定、路径与附件校验。"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from app.modules.mp.evidence.model import BizEvidenceMediaModel
from app.modules.tenant.project.model import BizProjectModel
from app.modules.tenant.project.schema import ProjectStatus
from app.modules.tenant.project_node.model import BizProjectNodeModel
from evidence_contract import (
    CATEGORY_CODES,
    NON_LIST_CATEGORY_CODE,
    AttachTag,
    CaptureMode,
    NonListScene,
    RetentionClass,
    resolve_retention,
)

DUTY_TAGS: tuple[str, ...] = (
    "方案论证",
    "人员核验",
    "材料验收",
    "旁站",
    "巡视",
    "验收",
    "隐患整改",
    "应急",
)

_FORMULA_PREFIX_CHARS = ("=", "+", "-", "@", "\t", "\r")
_FORMULA_CORE_CHARS = ("=", "+", "-", "@")

_APPROVAL_ALLOWED_EXTENSIONS: dict[str, set[str]] = {
    ".jpg": {"image/jpeg", "image/jpg"},
    ".jpeg": {"image/jpeg", "image/jpg"},
    ".png": {"image/png"},
    ".pdf": {"application/pdf"},
}
APPROVAL_MAX_BYTES = 10 * 1024 * 1024  # 10 MiB
_CN_TZ = timezone(timedelta(hours=8))

_RE_SCHEME = re.compile(r"方案|论证|细则")
_RE_PERSONNEL = re.compile(r"资格|人员|核查|到岗|持证|交底")
_RE_MATERIAL = re.compile(r"材料|壁厚|进场|设备|合格证|登记|铭牌|检验")
_RE_SIDE_STATION = re.compile(r"旁站|开挖|搭设|吊装|升降|浇筑|试吊|安装|拆除|顶升|锚固")
_RE_PATROL = re.compile(r"巡视|监测|巡测|构造|环境|督查|检查")
_RE_ACCEPTANCE = re.compile(r"验收|举牌")
_RE_EMERGENCY = re.compile(r"应急|预警|险情|事故|抢险|停工")


def derive_duty_tags(
    *,
    category_code: str,
    stage_code: str,
    attach_tag: str | None = None,
    rectify_flag: str | None = None,
    is_accident: bool = False,
    process_name: str | None = None,
    sub_table_group: str | None = None,
    node_status: str | None = None,
) -> list[str]:
    """8 类履职标签确定性映射（PRD §5.7.1 BR-41：不新增阻塞 G-01 的必填手标字段）。"""
    tags: set[str] = set()
    text = f"{process_name or ''} {sub_table_group or ''}"

    if attach_tag == "LZ" or _RE_SCHEME.search(text):
        tags.add("方案论证")
    if _RE_PERSONNEL.search(text):
        tags.add("人员核验")
    if _RE_MATERIAL.search(text):
        tags.add("材料验收")
    if _RE_SIDE_STATION.search(text):
        tags.add("旁站")
    if attach_tag == "JC" or _RE_PATROL.search(text):
        tags.add("巡视")
    if stage_code == "03" or _RE_ACCEPTANCE.search(text):
        tags.add("验收")
    if (
        attach_tag in {"QZ", "GZ", "HW"}
        or rectify_flag in {"QZ", "GZ", "HW"}
        or node_status in {"pending_rectify", "closed_rectified"}
    ):
        tags.add("隐患整改")
    if (
        attach_tag == "YJ"
        or is_accident
        or category_code == NON_LIST_CATEGORY_CODE
        or _RE_EMERGENCY.search(text)
    ):
        tags.add("应急")

    if not tags:
        if stage_code == "01":
            tags.add("方案论证")
        elif stage_code == "03":
            tags.add("验收")
        else:
            tags.add("巡视")

    return [tag for tag in DUTY_TAGS if tag in tags]


def sanitize_excel_cell(value: Any) -> Any:
    """防 Excel / CSV 公式注入：=,+,-,@,\t,\r 开头（含去除前导空白/控制符后命中）统一前置单引号。"""
    if value is None or isinstance(value, (int, float, bool)):
        return value
    text = str(value)
    if not text:
        return text
    if text[0] in _FORMULA_PREFIX_CHARS:
        return f"'{text}"
    stripped = text.lstrip(" \t\r\n\v\f")
    if stripped and stripped[0] in _FORMULA_CORE_CHARS:
        return f"'{text}"
    return text


def escape_like(value: str) -> str:
    """转义 SQL LIKE 通配符。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def add_years_safe(base: date, years: int) -> date:
    """按自然年累加日期，闰年 2 月 29 日安全回落至目标年 2 月 28 日。"""
    try:
        return base.replace(year=base.year + years)
    except ValueError:
        return base.replace(year=base.year + years, day=28)


def category_display_name(code: str) -> str:
    if code == NON_LIST_CATEGORY_CODE:
        return "00_非清单影像"
    name = CATEGORY_CODES.get(code)
    return f"{code}_{name}" if name else code


def build_content_disposition(filename: str) -> str:
    """RFC 5987 安全的附件下载响应头。"""
    safe = filename.replace("\r", "").replace("\n", "").replace('"', "_").replace("\\", "_")
    ascii_fallback = re.sub(r"[^A-Za-z0-9._-]", "_", safe) or "download"
    return f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(safe)}'


def ensure_private_dir(path: Path) -> None:
    """创建并校验私有目录权限 0700（POSIX）。"""
    created = False
    try:
        path.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        pass
    else:
        created = True
    if os.name != "posix":
        return
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise OSError(f"私有存储路径不是目录: {path}")
    if created:
        os.chmod(path, 0o700, follow_symlinks=False)
        info = path.lstat()
    if stat.S_IMODE(info.st_mode) != 0o700:
        os.chmod(path, 0o700, follow_symlinks=False)


def safe_b304_zip_arcname(storage_path: str) -> str:
    """校验并返回合法 6 段 B304 逻辑归档相对路径（阻断绝对路径、反斜杠与 .. 穿越）。"""
    raw = (storage_path or "").strip()
    if not raw or raw.startswith("/") or "\\" in raw or "\x00" in raw:
        raise ValueError(f"非法 B304 归档路径: {storage_path!r}")
    parts = PurePosixPath(raw).parts
    if len(parts) != 6:
        raise ValueError(f"B304 路径必须严格为 6 段相对路径，实际 {len(parts)} 段: {storage_path!r}")
    if any(p in {"", ".", ".."} for p in parts):
        raise ValueError(f"B304 路径包含非法导航段: {storage_path!r}")
    return "/".join(parts)


@dataclass(frozen=True, slots=True)
class MediaRetentionEvaluation:
    """单对象四档留存与到期判定结果（含 DEC-005 §六 风险节点全量永久保底）。"""

    retention_class: str
    archive_policy: str
    cloud_policy: str
    retention_years: int | None
    actual_completion_date: date | None
    retain_until_date: date | None
    risk_node_permanent_floor: bool
    disposal_state: str  # permanent_locked | uncompleted_locked | retained_locked | expired_disposable | disposed
    disposable: bool
    reason: str


def attested_to_cn_date(dt: datetime | None) -> date | None:
    """将平台存证时间戳（UTC，兼容 SQLite naive 读回）转为东八区日期。"""
    if dt is None:
        return None
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return aware.astimezone(_CN_TZ).date()


def evaluate_media_retention(
    media: BizEvidenceMediaModel,
    project: BizProjectModel,
    node: BizProjectNodeModel | None,
    *,
    today: date | None = None,
    project_last_attested_date: date | None = None,
) -> MediaRetentionEvaluation:
    """严格落实四档留存期与 DEC-005 §六 风险节点（has_defect=true）全量永久保底。"""
    current_day = today or datetime.now(_CN_TZ).date()
    tags: set[AttachTag] = set()
    if media.attach_tag:
        try:
            tags.add(AttachTag(media.attach_tag))
        except ValueError:
            pass
    if media.rectify_flag in {"QZ", "GZ", "HW"}:
        tags.add(AttachTag(media.rectify_flag))

    nonlist_scene: NonListScene | None = None
    if media.nonlist_scene:
        try:
            nonlist_scene = NonListScene(media.nonlist_scene)
        except ValueError:
            nonlist_scene = None

    decision = resolve_retention(
        capture_mode=CaptureMode(media.capture_mode),
        stage_code=media.stage_code,
        tags=frozenset(tags),
        accident_forensic=bool(media.is_accident),
        category_code=media.category_code,
        nonlist_scene=nonlist_scene,
    )

    risk_floor = bool(node is not None and node.has_defect)
    if risk_floor:
        retention_class = RetentionClass.SPECIAL_SCENE.value
        archive_policy = "permanent"
        cloud_policy = "项目全生命周期＋竣工后5年（风险节点全量永久保底，禁自动删除）"
        retention_years = 5
    else:
        retention_class = decision.retention_class.value
        archive_policy = decision.archive_policy.value
        cloud_policy = decision.cloud_policy
        retention_years = (
            decision.lifecycle_plus_years
            if decision.lifecycle_plus_years is not None
            else decision.post_completion_years
        )

    completion_date = project.actual_completion_date
    media_attested_cn_date = attested_to_cn_date(media.attested_at)
    if completion_date is not None and retention_years is not None:
        # T-0028 DoD #7 / T-0036-E-P0-01：防倒填历史竣工日期兜底
        # RetainUntilDate = max(actual_completion_date, 项目最后一条已固化证据 B302 日期) + 3/5 年
        base_candidates = [
            d
            for d in (completion_date, project_last_attested_date, media_attested_cn_date)
            if d is not None
        ]
        base_date: date | None = max(base_candidates)
        retain_until = add_years_safe(base_date, retention_years)
    else:
        base_date = completion_date
        retain_until = None

    if media.status == "disposed":
        return MediaRetentionEvaluation(
            retention_class=retention_class,
            archive_policy=archive_policy,
            cloud_policy=cloud_policy,
            retention_years=retention_years,
            actual_completion_date=completion_date,
            retain_until_date=retain_until,
            risk_node_permanent_floor=risk_floor,
            disposal_state="disposed",
            disposable=False,
            reason="已按线下签字审批单完成受控逻辑销毁并永久留存台账",
        )

    if archive_policy == "permanent":
        detail = (
            "属于存在隐患/风险节点（has_defect=true）关联证据，全量按永久档保底，严禁销毁"
            if risk_floor
            else "属于永久归档类别（隐患闭环/应急/督查/事故/00非清单/V类），严禁销毁"
        )
        return MediaRetentionEvaluation(
            retention_class=retention_class,
            archive_policy=archive_policy,
            cloud_policy=cloud_policy,
            retention_years=retention_years,
            actual_completion_date=completion_date,
            retain_until_date=retain_until,
            risk_node_permanent_floor=risk_floor,
            disposal_state="permanent_locked",
            disposable=False,
            reason=detail,
        )

    if project.status != ProjectStatus.COMPLETED or completion_date is None:
        return MediaRetentionEvaluation(
            retention_class=retention_class,
            archive_policy=archive_policy,
            cloud_policy=cloud_policy,
            retention_years=retention_years,
            actual_completion_date=completion_date,
            retain_until_date=None,
            risk_node_permanent_floor=False,
            disposal_state="uncompleted_locked",
            disposable=False,
            reason="项目尚未竣工或未固化实际竣工日期，禁止销毁",
        )

    assert retain_until is not None
    if current_day < retain_until:
        if base_date is not None and completion_date is not None and base_date > completion_date:
            locked_reason = (
                f"尚未满 {retention_years} 年强制留存期，按竣工日期与项目末次存证日期取较晚值起算"
                f"（到期日：{retain_until.isoformat()}），禁止销毁"
            )
        else:
            locked_reason = f"尚未满 {retention_years} 年强制留存期（到期日：{retain_until.isoformat()}），禁止销毁"
        return MediaRetentionEvaluation(
            retention_class=retention_class,
            archive_policy=archive_policy,
            cloud_policy=cloud_policy,
            retention_years=retention_years,
            actual_completion_date=completion_date,
            retain_until_date=retain_until,
            risk_node_permanent_floor=False,
            disposal_state="retained_locked",
            disposable=False,
            reason=locked_reason,
        )

    return MediaRetentionEvaluation(
        retention_class=retention_class,
        archive_policy=archive_policy,
        cloud_policy=cloud_policy,
        retention_years=retention_years,
        actual_completion_date=completion_date,
        retain_until_date=retain_until,
        risk_node_permanent_floor=False,
        disposal_state="expired_disposable",
        disposable=True,
        reason=f"已满 {retention_years} 年留存期（到期日：{retain_until.isoformat()}），凭线下签字审批单与二次密码核验可受控销毁",
    )


def validate_approval_attachment(filename: str, content_type: str | None, payload: bytes) -> tuple[str, str]:
    """校验《影像资料到期销毁审批单》附件扩展名、大小与文件头魔数。"""
    clean_name = Path((filename or "").strip()).name
    if not clean_name or clean_name in {".", ".."} or "\\" in clean_name or "/" in clean_name or "\x00" in clean_name:
        raise ValueError("审批单附件文件名非法")
    ext = Path(clean_name).suffix.lower()
    allowed_types = _APPROVAL_ALLOWED_EXTENSIONS.get(ext)
    if not allowed_types:
        raise ValueError("审批单附件仅支持 .jpg/.jpeg/.png/.pdf 格式")
    if not payload:
        raise ValueError("审批单附件内容不能为空")
    if len(payload) > APPROVAL_MAX_BYTES:
        raise ValueError("审批单附件大小不能超过 10 MiB")

    if ext in {".jpg", ".jpeg"}:
        if not payload.startswith(b"\xff\xd8\xff"):
            raise ValueError("审批单 JPG 附件魔数校验失败")
        norm_type = "image/jpeg"
    elif ext == ".png":
        if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("审批单 PNG 附件魔数校验失败")
        norm_type = "image/png"
    else:
        if not payload.startswith(b"%PDF-"):
            raise ValueError("审批单 PDF 附件魔数校验失败")
        norm_type = "application/pdf"

    declared = (content_type or "").strip().lower()
    if declared and declared not in allowed_types and declared != "application/octet-stream":
        raise ValueError(f"审批单附件 Content-Type ({declared}) 与扩展名 ({ext}) 不匹配")
    return clean_name, norm_type
