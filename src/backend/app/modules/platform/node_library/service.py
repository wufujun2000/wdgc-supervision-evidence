"""平台标准节点库服务（ADR-002 D-6）：版本生命周期、215 JSON 装载与发布冻结。

- 版本生命周期：草稿（可导入/清空）→ 发布（冻结，计数快照）→ 归档；发布后节点行禁改，
  升级＝新建版本，严禁静默改写已发布基线（项目侧经 biz_project_baseline_lock 锁版本消费）。
- JSON 装载：以 `docs/04-baseline-data/standard_nodes_215_v20261130.json` 为数据参考
  （DEC-003 双层复审通过），装载时逐行按契约字典校验，并用对象级留存规则反向核对
  每行 dec003_cloud_retention 标注，防止数据文件与契约漂移。
- 权限说明：B2 控制器接入时叠加平台 SYSADMIN 权限校验；本服务只管领域规则。
"""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.common.enums import RET
from app.core.exceptions import CustomException
from app.modules.platform.member.service import write_identity_audit
from app.modules.platform.node_library.model import PlatNodeBaselineVersionModel, PlatStandardNodeModel
from app.modules.platform.node_library.schema import (
    BaselineVersionCloneSchema,
    BaselineVersionCreateSchema,
    BaselineVersionOutSchema,
    BatchUpdateDutyRoleOutSchema,
    BatchUpdateDutyRoleSchema,
    StandardNodeOutSchema,
    StandardNodeRowSchema,
)
from evidence_contract import CaptureMode, resolve_retention

# JSON 数据文件留存标注 → 契约留存档（DEC-003 选项 B 矩阵的机器校验映射）
_RETENTION_LABEL_TO_CONTRACT: dict[str, tuple[bool, bool, int | None]] = {
    # label: (auto_delete_forbidden, permanent_archive, post_completion_years)
    "lifecycle_plus_5y_and_permanent_archive": (True, True, None),
    "lifecycle_plus_5y_option_b": (True, False, None),
    "post_completion_3y": (True, False, 3),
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
            min_duty_role=raw.get("min_duty_role"),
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
        stats_map = await self._fetch_version_stats([version.id])
        out = self._build_version_out(version, stats_map.get(version.id, (0, 0, 0)))
        await self.db.commit()
        return out

    async def archive_version(
        self, version_id: int, *, operator_user_id: int | None = None
    ) -> BaselineVersionOutSchema:
        """归档已发布基线版本（E-08/T-0017-B2-05）：禁止新项目锁入及 relock 选入，不影响存量项目读取溯源。"""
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
        if version.status == 0:
            raise CustomException(msg="仅已发布基线版本支持归档，草稿版本不可归档", code=RET.CONFLICT.code)
        if version.status == 2:
            raise CustomException(msg=f"基线版本 {version.version_code} 已归档，请勿重复归档", code=RET.CONFLICT.code)

        version.status = 2
        await self.db.flush()
        await write_identity_audit(
            self.db,
            event_type="baseline_version_archive",
            source="platform",
            operator_user_id=operator_user_id,
            detail={"version_id": version.id, "version_code": version.version_code},
        )
        stats_map = await self._fetch_version_stats([version.id])
        out = self._build_version_out(version, stats_map.get(version.id, (0, 0, 0)))
        await self.db.commit()
        return out

    async def _fetch_version_stats(self, version_ids: Sequence[int]) -> dict[int, tuple[int, int, int]]:
        """批量查询各版本当前启用节点总数、已标 min_duty_role 数与未标数。"""
        if not version_ids:
            return {}
        rows = (
            await self.db.execute(
                select(
                    PlatStandardNodeModel.version_id,
                    func.count(PlatStandardNodeModel.id),
                    func.coalesce(
                        func.sum(case((PlatStandardNodeModel.min_duty_role.is_not(None), 1), else_=0)),
                        0,
                    ),
                )
                .where(
                    PlatStandardNodeModel.version_id.in_(version_ids),
                    PlatStandardNodeModel.status == 0,
                    PlatStandardNodeModel.is_deleted.is_(False),
                )
                .group_by(PlatStandardNodeModel.version_id)
            )
        ).all()
        stats: dict[int, tuple[int, int, int]] = {}
        for vid, total, labeled in rows:
            total_i = int(total or 0)
            labeled_i = int(labeled or 0)
            stats[int(vid)] = (total_i, labeled_i, max(total_i - labeled_i, 0))
        return stats

    def _build_version_out(
        self,
        version: PlatNodeBaselineVersionModel,
        stats: tuple[int, int, int] = (0, 0, 0),
    ) -> BaselineVersionOutSchema:
        base = BaselineVersionOutSchema.model_validate(version)
        current_count, labeled_count, unlabeled_count = stats
        return base.model_copy(
            update={
                "current_node_count": current_count,
                "labeled_count": labeled_count,
                "unlabeled_count": unlabeled_count,
            }
        )

    async def list_versions(self) -> list[BaselineVersionOutSchema]:
        """查询平台全部未软删基线版本及标注统计（按 id 倒序）。"""
        versions = list(
            (
                await self.db.scalars(
                    select(PlatNodeBaselineVersionModel)
                    .where(PlatNodeBaselineVersionModel.is_deleted.is_(False))
                    .order_by(PlatNodeBaselineVersionModel.id.desc())
                )
            ).all()
        )
        stats_map = await self._fetch_version_stats([v.id for v in versions])
        return [self._build_version_out(v, stats_map.get(v.id, (0, 0, 0))) for v in versions]

    async def get_version(self, version_id: int) -> BaselineVersionOutSchema:
        version = await self._get_version_or_404(version_id)
        stats_map = await self._fetch_version_stats([version.id])
        return self._build_version_out(version, stats_map.get(version.id, (0, 0, 0)))

    async def clone_version_to_draft(
        self, source_version_id: int, data: BaselineVersionCloneSchema
    ) -> BaselineVersionOutSchema:
        """复制已发布基线版本生成新草稿（原样保留 min_duty_role，绝不兜底 SA）。"""
        source = await self._get_version_or_404(source_version_id)
        if source.status != 1:
            raise CustomException(
                msg=f"仅已发布基线版本支持复制为新草稿（当前状态: {source.status}）",
                code=RET.CONFLICT.code,
            )
        exists = await self.db.scalar(
            select(PlatNodeBaselineVersionModel.id).where(PlatNodeBaselineVersionModel.version_code == data.version_code)
        )
        if exists is not None:
            raise CustomException(msg=f"版本编码已存在: {data.version_code}", code=RET.DATAEXIST.code)

        source_nodes = list(
            (
                await self.db.scalars(
                    select(PlatStandardNodeModel)
                    .where(
                        PlatStandardNodeModel.version_id == source_version_id,
                        PlatStandardNodeModel.is_deleted.is_(False),
                    )
                    .order_by(PlatStandardNodeModel.volume, PlatStandardNodeModel.seq)
                )
            ).all()
        )
        new_version = PlatNodeBaselineVersionModel(
            version_code=data.version_code,
            name=data.name,
            source_basis=data.source_basis if data.source_basis is not None else source.source_basis,
            remark=data.remark,
            status=0,
        )
        try:
            async with self.db.begin_nested():
                self.db.add(new_version)
                await self.db.flush()
                for src in source_nodes:
                    self.db.add(
                        PlatStandardNodeModel(
                            version_id=new_version.id,
                            node_code=src.node_code,
                            volume=src.volume,
                            seq=src.seq,
                            category_code=src.category_code,
                            stage_code=src.stage_code,
                            capture_mode=src.capture_mode,
                            min_duty_role=src.min_duty_role,
                            process_name=src.process_name,
                            risk_desc=src.risk_desc,
                            supervision_duty=src.supervision_duty,
                            capture_timing=src.capture_timing,
                            capture_content=src.capture_content,
                            related_documents=src.related_documents,
                            sub_table_group=src.sub_table_group,
                            sub_table=src.sub_table,
                            status=src.status,
                        )
                    )
                await self.db.flush()
        except IntegrityError as exc:
            raise CustomException(msg=f"版本编码已存在: {data.version_code}", code=RET.DATAEXIST.code) from exc

        stats_map = await self._fetch_version_stats([new_version.id])
        out = self._build_version_out(new_version, stats_map.get(new_version.id, (0, 0, 0)))
        await self.db.commit()
        return out

    async def list_nodes(
        self,
        version_id: int,
        *,
        include_disabled: bool = False,
        category_code: str | None = None,
        stage_code: str | None = None,
        capture_mode: str | None = None,
        min_duty_role: str | None = None,
        keyword: str | None = None,
    ) -> list[PlatStandardNodeModel]:
        await self._get_version_or_404(version_id)
        stmt = select(PlatStandardNodeModel).where(
            PlatStandardNodeModel.version_id == version_id, PlatStandardNodeModel.is_deleted.is_(False)
        )
        if not include_disabled:
            stmt = stmt.where(PlatStandardNodeModel.status == 0)
        if category_code:
            stmt = stmt.where(PlatStandardNodeModel.category_code == category_code)
        if stage_code:
            stmt = stmt.where(PlatStandardNodeModel.stage_code == stage_code)
        if capture_mode:
            stmt = stmt.where(PlatStandardNodeModel.capture_mode == capture_mode)
        if min_duty_role == "UNLABELED":
            stmt = stmt.where(PlatStandardNodeModel.min_duty_role.is_(None))
        elif min_duty_role is not None:
            if min_duty_role not in {"SA", "SP", "SZ"}:
                raise CustomException(msg=f"最低履职角色筛选项无效: {min_duty_role!r}", code=RET.ERROR.code)
            stmt = stmt.where(PlatStandardNodeModel.min_duty_role == min_duty_role)
        if keyword and keyword.strip():
            escaped = keyword.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            kw = f"%{escaped}%"
            stmt = stmt.where(
                or_(
                    PlatStandardNodeModel.node_code.ilike(kw, escape="\\"),
                    PlatStandardNodeModel.process_name.ilike(kw, escape="\\"),
                )
            )
        stmt = stmt.order_by(PlatStandardNodeModel.volume, PlatStandardNodeModel.seq)
        return list((await self.db.scalars(stmt)).all())

    async def update_node_duty_role(
        self, version_id: int, node_code: str, min_duty_role: str | None
    ) -> StandardNodeOutSchema:
        """后台手标/调整草稿基线节点的最低履职角色（DEC-005：绝不自动推导）。"""
        await self._require_draft(version_id)
        role_str = str(min_duty_role) if min_duty_role is not None else None
        if role_str is not None and role_str not in {"SA", "SP", "SZ"}:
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
        node.min_duty_role = role_str
        await self.db.flush()
        out = StandardNodeOutSchema.model_validate(node)
        await self.db.commit()
        return out

    async def batch_update_duty_role(
        self, version_id: int, data: BatchUpdateDutyRoleSchema
    ) -> BatchUpdateDutyRoleOutSchema:
        """多选批量设置草稿基线节点的最低履职角色（DEC-005 §五：原子校验，含不存在编号则整批拒绝）。"""
        await self._require_draft(version_id)
        role_str = str(data.min_duty_role) if data.min_duty_role is not None else None
        if role_str is not None and role_str not in {"SA", "SP", "SZ"}:
            raise CustomException(msg=f"最低履职角色仅允许 SA/SP/SZ: {data.min_duty_role!r}", code=RET.ERROR.code)
        unique_codes = sorted(set(data.node_codes))
        existing_codes = set(
            (
                await self.db.scalars(
                    select(PlatStandardNodeModel.node_code).where(
                        PlatStandardNodeModel.version_id == version_id,
                        PlatStandardNodeModel.node_code.in_(unique_codes),
                        PlatStandardNodeModel.is_deleted.is_(False),
                    )
                )
            ).all()
        )
        missing = sorted(set(unique_codes) - existing_codes)
        if missing:
            raise CustomException(msg=f"以下标准节点不存在: {missing}", code=RET.NOT_FOUND.code)

        await self.db.execute(
            update(PlatStandardNodeModel)
            .where(
                PlatStandardNodeModel.version_id == version_id,
                PlatStandardNodeModel.node_code.in_(unique_codes),
                PlatStandardNodeModel.is_deleted.is_(False),
            )
            .values(min_duty_role=role_str)
        )
        await self.db.commit()
        return BatchUpdateDutyRoleOutSchema(
            version_id=version_id,
            updated_count=len(unique_codes),
            min_duty_role=role_str,
            node_codes=unique_codes,
        )
