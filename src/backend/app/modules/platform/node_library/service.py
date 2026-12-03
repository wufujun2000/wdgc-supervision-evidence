"""平台标准节点库服务（ADR-002 D-6）：版本生命周期、215 JSON 装载与发布冻结。

- 版本生命周期：草稿（可导入/清空）→ 发布（冻结，计数快照）→ 归档；发布后节点行禁改，
  升级＝新建版本，严禁静默改写已发布基线（项目侧经 biz_project_baseline_lock 锁版本消费）。
- JSON 装载：以 `docs/04-baseline-data/standard_nodes_215_v20261130.json` 为数据参考
  （DEC-003 双层复审通过），装载时逐行按契约字典校验，并用对象级留存规则反向核对
  每行 dec003_cloud_retention 标注，防止数据文件与契约漂移。
- 权限说明：B2 控制器接入时叠加平台 SYSADMIN 权限校验；本服务只管领域规则。
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
from app.modules.platform.node_library.schema import (
    BaselineVersionCreateSchema,
    BaselineVersionOutSchema,
    StandardNodeOutSchema,
    StandardNodeRowSchema,
)
from evidence_contract import CaptureMode, resolve_retention

# JSON 数据文件留存标注 → 契约留存档（DEC-003 选项 B 矩阵的机器校验映射）
_RETENTION_LABEL_TO_CONTRACT: dict[str, tuple[bool, bool, int | None]] = {
    # label: (auto_delete_forbidden, permanent_archive, post_completion_years)
    "lifecycle_plus_5y_and_permanent_archive": (True, True, None),
    "lifecycle_plus_5y_option_b": (True, False, None),
    "post_completion_3y": (False, False, 3),
}


def load_standard_nodes_json(path: str | Path) -> list[StandardNodeRowSchema]:
    """解析并校验 215 条标准节点 JSON（结构校验＋汇总计数＋留存标注同构核对）。"""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    raw_nodes = payload.get("nodes")
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise CustomException(msg="节点 JSON 缺少 nodes 数组", code=RET.DATAERR.code)

    rows: list[StandardNodeRowSchema] = []
    for raw in raw_nodes:
        row = StandardNodeRowSchema(
            node_code=raw["node_code"],
            volume=raw["volume"],
            seq=raw["seq"],
            category_code=raw["category_code"],
            stage_code=raw["stage_code"],
            capture_mode=raw["capture_mode"],
            process_name=raw["process_name"],
            risk_desc=raw.get("risk_desc"),
            supervision_duty=raw.get("supervision_duty"),
            capture_timing=raw.get("capture_timing"),
            capture_content=raw.get("capture_content"),
            related_documents=raw.get("related_documents"),
            sub_table_group=raw.get("sub_table_group"),
            sub_table=raw.get("sub_table"),
        )
        _check_retention_label(row, raw.get("dec003_cloud_retention"))
        rows.append(row)

    node_codes = [row.node_code for row in rows]
    if len(set(node_codes)) != len(node_codes):
        raise CustomException(msg="节点 JSON 存在重复 node_code", code=RET.DATAERR.code)

    summary = payload.get("summary") or {}
    if summary:
        _check_summary(summary, rows)
    return rows


def _check_retention_label(row: StandardNodeRowSchema, label: object) -> None:
    """用契约三维留存规则反向核对数据文件每行标注（V/P＋03 验收两维，特殊场景为对象级不入节点行）。"""
    if label is None:
        return
    expected = _RETENTION_LABEL_TO_CONTRACT.get(str(label))
    if expected is None:
        raise CustomException(msg=f"节点 {row.node_code} 留存标注未知: {label!r}", code=RET.DATAERR.code)
    decision = resolve_retention(capture_mode=row.capture_mode, stage_code=row.stage_code)
    actual = (decision.auto_delete_forbidden, decision.archive_policy.value == "permanent", decision.post_completion_years)
    if actual != expected:
        raise CustomException(
            msg=f"节点 {row.node_code} 留存标注 {label} 与契约规则 {decision.retention_class} 不一致",
            code=RET.DATAERR.code,
        )


def _check_summary(summary: dict, rows: list[StandardNodeRowSchema]) -> None:
    """汇总计数核对：总数、V/P、阶段分布、分册分布（防数据文件被局部篡改）。"""
    total = summary.get("total_nodes")
    if total is not None and total != len(rows):
        raise CustomException(msg=f"节点总数 {len(rows)} 与汇总 {total} 不一致", code=RET.DATAERR.code)
    by_mode = summary.get("by_capture_mode") or {}
    v_actual = sum(1 for row in rows if row.capture_mode is CaptureMode.VIDEO_PLUS_PHOTO)
    if by_mode.get("V") is not None and by_mode["V"] != v_actual:
        raise CustomException(msg="V 类节点数与汇总不一致", code=RET.DATAERR.code)
    if by_mode.get("P") is not None and by_mode["P"] != len(rows) - v_actual:
        raise CustomException(msg="P 类节点数与汇总不一致", code=RET.DATAERR.code)
    by_stage = summary.get("by_stage") or {}
    for stage_code, expected in by_stage.items():
        actual = sum(1 for row in rows if row.stage_code == stage_code)
        if actual != expected:
            raise CustomException(msg=f"阶段 {stage_code} 节点数 {actual} 与汇总 {expected} 不一致", code=RET.DATAERR.code)


class BaselineService:
    """平台基线版本生命周期服务（B2 控制器接入时叠加 SYSADMIN 权限）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_draft_version(self, data: BaselineVersionCreateSchema) -> BaselineVersionOutSchema:
        exists = await self.db.scalar(
            select(PlatNodeBaselineVersionModel.id).where(PlatNodeBaselineVersionModel.version_code == data.version_code)
        )
        if exists is not None:
            raise CustomException(msg=f"版本编码已存在: {data.version_code}", code=RET.DATAEXIST.code)
        version = PlatNodeBaselineVersionModel(
            version_code=data.version_code, name=data.name, source_basis=data.source_basis, remark=data.remark, status=0
        )
        self.db.add(version)
        await self.db.flush()
        out = BaselineVersionOutSchema.model_validate(version)
        await self.db.commit()
        return out

    async def _get_version_or_404(self, version_id: int) -> PlatNodeBaselineVersionModel:
        version = await self.db.get(PlatNodeBaselineVersionModel, version_id)
        if version is None or version.is_deleted:
            raise CustomException(msg=f"基线版本不存在: {version_id}", code=RET.NOT_FOUND.code)
        return version

    async def _require_draft(self, version_id: int) -> PlatNodeBaselineVersionModel:
        """B-05：对草稿版本行加写锁/FOR UPDATE，防止并发导入与发版竞态篡改已发布基线。"""
        conditions = (
            PlatNodeBaselineVersionModel.id == version_id,
            PlatNodeBaselineVersionModel.is_deleted.is_(False),
        )
        if self.db.get_bind().dialect.name != "sqlite":
            version = await self.db.scalar(select(PlatNodeBaselineVersionModel).where(*conditions).with_for_update())
        else:
            await self.db.execute(
                update(PlatNodeBaselineVersionModel).where(*conditions).values(status=PlatNodeBaselineVersionModel.status)
            )
            version = await self.db.scalar(select(PlatNodeBaselineVersionModel).where(*conditions))
        if version is None or version.is_deleted:
            raise CustomException(msg=f"基线版本不存在: {version_id}", code=RET.NOT_FOUND.code)
        if version.status != 0:
            raise CustomException(msg=f"版本 {version.version_code} 已发布/归档，禁止改写（升级请新建版本）", code=RET.CONFLICT.code)
        return version

    async def import_nodes(self, version_id: int, rows: list[StandardNodeRowSchema]) -> int:
        """向草稿版本导入节点行（整体校验通过后落库；批次内/库内重复 node_code 均拒绝）。"""
        if not rows:
            raise CustomException(msg="导入节点列表不能为空", code=RET.DATAERR.code)
        await self._require_draft(version_id)
        seen: set[str] = set()
        batch_duplicated: set[str] = set()
        for row in rows:
            if row.node_code in seen:
                batch_duplicated.add(row.node_code)
            seen.add(row.node_code)
        if batch_duplicated:
            raise CustomException(msg=f"导入批次内节点编号重复: {sorted(batch_duplicated)}", code=RET.DATAEXIST.code)
        existing = set(
            (await self.db.scalars(select(PlatStandardNodeModel.node_code).where(PlatStandardNodeModel.version_id == version_id)))
            .all()
        )
        duplicated = existing.intersection(seen)
        if duplicated:
            raise CustomException(msg=f"节点编号已存在: {sorted(duplicated)}", code=RET.DATAEXIST.code)
        try:
            async with self.db.begin_nested():
                for row in rows:
                    self.db.add(
                        PlatStandardNodeModel(
                            version_id=version_id,
                            node_code=row.node_code,
                            volume=row.volume,
                            seq=row.seq,
                            category_code=row.category_code,
                            stage_code=row.stage_code,
                            capture_mode=str(row.capture_mode),
                            min_duty_role=str(row.min_duty_role) if row.min_duty_role else None,
                            process_name=row.process_name,
                            risk_desc=row.risk_desc,
                            supervision_duty=row.supervision_duty,
                            capture_timing=row.capture_timing,
                            capture_content=row.capture_content,
                            related_documents=row.related_documents,
                            sub_table_group=row.sub_table_group,
                            sub_table=row.sub_table,
                            status=0,
                        )
                    )
                await self.db.flush()
        except IntegrityError as exc:
            raise CustomException(msg="节点编号与同版本已有节点冲突", code=RET.DATAEXIST.code) from exc
        await self.db.commit()
        return len(rows)

    async def publish_version(self, version_id: int) -> BaselineVersionOutSchema:
        """发布版本：非空校验＋仅统计启用行(status=0)计数快照＋冻结（此后节点行只读）。"""
        version = await self._require_draft(version_id)
        counts = (
            await self.db.execute(
                select(
                    func.count(PlatStandardNodeModel.id),
                    func.coalesce(func.sum(case((PlatStandardNodeModel.capture_mode == "V", 1), else_=0)), 0),
                ).where(
                    PlatStandardNodeModel.version_id == version_id,
                    PlatStandardNodeModel.status == 0,
                    PlatStandardNodeModel.is_deleted.is_(False),
                )
            )
        ).one()
        total, v_count = int(counts[0]), int(counts[1])
        if total == 0:
            raise CustomException(msg="无启用节点，空版本禁止发布", code=RET.CONFLICT.code)
        version.status = 1
        version.node_count = total
        version.v_count = v_count
        version.p_count = total - v_count
        version.published_time = datetime.now(UTC)
        await self.db.flush()
        out = BaselineVersionOutSchema.model_validate(version)
        await self.db.commit()
        return out

    async def list_nodes(self, version_id: int, *, include_disabled: bool = False) -> list[PlatStandardNodeModel]:
        await self._get_version_or_404(version_id)
        stmt = select(PlatStandardNodeModel).where(
            PlatStandardNodeModel.version_id == version_id, PlatStandardNodeModel.is_deleted.is_(False)
        )
        if not include_disabled:
            stmt = stmt.where(PlatStandardNodeModel.status == 0)
        stmt = stmt.order_by(PlatStandardNodeModel.volume, PlatStandardNodeModel.seq)
        return list((await self.db.scalars(stmt)).all())

    async def update_node_duty_role(
        self, version_id: int, node_code: str, min_duty_role: str | None
    ) -> StandardNodeOutSchema:
        """后台手标/调整草稿基线节点的最低履职角色（DEC-005：绝不自动推导）。"""
        await self._require_draft(version_id)
        if min_duty_role is not None and min_duty_role not in {"SA", "SP", "SZ"}:
            raise CustomException(msg=f"最低履职角色仅允许 SA/SP/SZ: {min_duty_role!r}", code=RET.ERROR.code)
        node = (
            await self.db.execute(
                select(PlatStandardNodeModel).where(
                    PlatStandardNodeModel.version_id == version_id,
                    PlatStandardNodeModel.node_code == node_code,
                    PlatStandardNodeModel.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if node is None:
            raise CustomException(msg=f"标准节点不存在: {node_code}", code=RET.NOT_FOUND.code)
        node.min_duty_role = min_duty_role
        await self.db.flush()
        out = StandardNodeOutSchema.model_validate(node)
        await self.db.commit()
        return out
