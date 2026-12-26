"""5-Sheet 法定履约台账与 99_竣工归档总索引双总表 Excel 构建器（T-0036 DoD #2/#3）。

严格遵守：
- RULE-04 §4.4 五张表精确列数：18 / 9 / 9 / 12 / 11 列，通用表头 10 项；
- 类别编码仅 01~11（不造第 12 类），线下签字/专家人数/双签等栏目保持空白留白；
- 表 4 明示「工程暂停令必须由总监理工程师（SZ）签发」；
- 《单类危大专项证据分表》hazardClosedCount 严格按 project_node_id 去重统计；
- 全量字符串单元格经 sanitize_excel_cell 防公式注入。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.modules.mp.evidence.model import BizEvidenceMediaModel
from app.modules.platform.enterprise.model import EnterpriseModel
from app.modules.tenant.project.model import BizProjectModel
from app.modules.tenant.project_node.model import BizProjectNodeModel
from evidence_contract import CATEGORY_CODES, NON_LIST_CATEGORY_CODE, STAGE_NAMES

from .helpers import category_display_name, evaluate_media_retention, sanitize_excel_cell

_CN_TZ = timezone(timedelta(hours=8))

SHEET1_HEADERS: tuple[str, ...] = (
    "序号",
    "危大工程名称及部位",
    "工程类别(01~11危大类码)",
    "是否超过一定规模",
    "危大工程主要参数(开挖深度/跨度/高度/起重量等)",
    "专项施工方案编号",
    "专项方案总监审查(签字日期/执业印章)",
    "是否需专家论证",
    "专家论证情况(日期/专家人数/结论)",
    "监理实施细则(编制人/审批人/日期)",
    "第三方监测方案(审查情况(如有))",
    "专项巡视(次数)",
    "旁站关键部位/工序/次数",
    "监理通知单(编号/份数)",
    "工程暂停令(编号/份数)",
    "报告建设单位/住建主管部门情况",
    "危大工程验收(日期/结论)",
    "档案归档(情况)",
)

SHEET2_HEADERS: tuple[str, ...] = (
    "序号",
    "巡视日期",
    "危大工程名称/部位",
    "巡视内容（对照专项方案）",
    "现场实际情况描述",
    "发现问题及隐患",
    "处理措施（监理通知单编号/口头指令）",
    "整改闭环验证情况",
    "巡视监理人员",
)

SHEET3_HEADERS: tuple[str, ...] = (
    "序号",
    "旁站日期",
    "旁站开始/结束时间",
    "旁站关键部位/工序",
    "施工单位质检/安全员到岗情况",
    "施工情况及是否按专项方案实施",
    "发现问题及处理情况",
    "旁站监理人员",
    "备注",
)

SHEET4_HEADERS: tuple[str, ...] = (
    "序号",
    "签发日期",
    "文书类型(通知单/暂停令)",
    "文书编号",
    "问题描述",
    "依据条款",
    "签发人(总监/专监；暂停令须由SZ签发)",
    "施工单位回复日期",
    "整改闭环/复查意见",
    "是否报告建设单位",
    "是否报告住建主管部门",
    "备注",
)

SHEET5_HEADERS: tuple[str, ...] = (
    "序号",
    "验收日期",
    "危大工程名称及部位",
    "验收组织单位",
    "参加验收人员(建设/监理/施工/分包/监测)",
    "验收主要内容",
    "验收结论(合格/不合格)",
    "施工单位项目技术负责人签字",
    "总监理工程师签字",
    "验收标识牌设置情况",
    "备注",
)

MASTER_INDEX_HEADERS: tuple[str, ...] = (
    "序号",
    "危大类别",
    "施工阶段",
    "节点编号",
    "采集形态",
    "介质类型",
    "工点/部位",
    "工序/风险简述",
    "关联单据编号(B009)",
    "拍摄人工号(B008)",
    "上传人工号(B303)",
    "影像GUID(B011)",
    "SHA256(B301)",
    "留存档位",
    "完整性校验",
    "六段逻辑归档路径(B304)",
)

SPECIAL_INDEX_HEADERS: tuple[str, ...] = (
    "危大类别目录",
    "节点总数",
    "照片数量",
    "视频数量",
    "翻拍单据数量",
    "隐患已销项节点数",
    "异常阻断数",
    "专项归档核验备注",
)

_HEADER_FILL = PatternFill(start_color="DCE6F1", end_color="DCE6F1", fill_type="solid")
_HEADER_FONT = Font(bold=True, size=10)
_TITLE_FONT = Font(bold=True, size=13)


def _fmt_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(_CN_TZ).strftime("%Y-%m-%d")


def _split_doc_nos(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def build_statutory_ledger_data(
    project: BizProjectModel,
    enterprise: EnterpriseModel | None,
    nodes: list[BizProjectNodeModel],
    media_list: list[BizEvidenceMediaModel],
    *,
    director_name: str = "",
    specialty_engineers: str = "",
    user_label_map: dict[int, str] | None = None,
    header_overrides: dict[str, Any] | None = None,
) -> tuple[dict[str, str], dict[str, list[list[Any]]]]:
    """构造 10 项通用表头与 5 张法定明细表行数据（严格不改写第一段建项表）。"""
    overrides = header_overrides or {}
    location = "".join(
        p for p in (project.region_province, project.region_city, project.region_district, project.address) if p
    )
    compile_date = str(overrides.get("compile_date") or datetime.now(_CN_TZ).strftime("%Y-%m-%d"))

    header: dict[str, str] = {
        "工程名称": str(overrides.get("project_name") or project.name or ""),
        "工程地点": str(overrides.get("project_location") or location or ""),
        "建设单位": str(overrides.get("builder_unit") or project.owner_org_name or ""),
        "施工总承包单位": str(overrides.get("contractor_unit") or project.general_contractor_name or ""),
        "专业分包单位": str(overrides.get("subcontractor_unit") or ""),
        "监理单位": str(overrides.get("supervision_unit") or (enterprise.name if enterprise else "") or ""),
        "总监理工程师": str(overrides.get("director_name") or director_name or ""),
        "注册监理工程师注册号": str(overrides.get("director_reg_no") or ""),
        "专业监理工程师": str(overrides.get("specialty_engineers") or specialty_engineers or ""),
        "编制日期": compile_date,
    }

    labels = user_label_map or {}
    media_by_node: dict[int, list[BizEvidenceMediaModel]] = defaultdict(list)
    for m in media_list:
        if m.project_node_id is not None:
            media_by_node[m.project_node_id].append(m)

    def _actor_label(user_id: int | None, fallback_emp: str = "") -> str:
        if user_id is not None and user_id in labels:
            return labels[user_id]
        return fallback_emp

    def _node_docs(node_id: int) -> list[str]:
        seen: list[str] = []
        for m in media_by_node.get(node_id, []):
            for d in _split_doc_nos(m.related_doc_nos):
                if d not in seen:
                    seen.append(d)
        return seen

    # ── 表 1：危大工程监理履约总表（18 列，严格按 01~11 分类聚合）───────────
    by_cat: dict[str, list[BizProjectNodeModel]] = defaultdict(list)
    for n in nodes:
        if n.category_code in CATEGORY_CODES:
            by_cat[n.category_code].append(n)

    summary_rows: list[list[Any]] = []
    for idx, cat_code in enumerate(sorted(by_cat), start=1):
        cat_nodes = by_cat[cat_code]
        all_docs: list[str] = []
        for n in cat_nodes:
            for d in _node_docs(n.id):
                if d not in all_docs:
                    all_docs.append(d)
        scheme_docs = [d for d in all_docs if d.upper().startswith(("B.0.1", "LZ"))]
        notice_docs = [d for d in all_docs if d.upper().startswith("A.0.3")]
        suspend_docs = [d for d in all_docs if d.upper().startswith("A.0.5")]
        parts = list(dict.fromkeys(n.site_part for n in cat_nodes if n.site_part))[:3]
        patrol_cnt = sum(
            1 for n in cat_nodes if media_by_node.get(n.id) and ("巡视" in n.process_name or "监测" in n.process_name or n.capture_mode == "P")
        )
        side_cnt = sum(
            1
            for n in cat_nodes
            if media_by_node.get(n.id)
            and (n.capture_mode == "V" or any(k in n.process_name for k in ("旁站", "开挖", "搭设", "吊装")))
        )
        acc_nodes = [n for n in cat_nodes if n.stage_code == "03" and n.submitted_at is not None]
        closed_cnt = sum(1 for n in cat_nodes if n.node_status in {"closed_normal", "closed_rectified"})
        summary_rows.append(
            [
                idx,
                f"{CATEGORY_CODES[cat_code]}（{'、'.join(parts)}）" if parts else CATEGORY_CODES[cat_code],
                f"{cat_code} {CATEGORY_CODES[cat_code]}",
                "",  # 线下填报留白
                "",  # 线下填报留白
                "、".join(scheme_docs),
                "",  # 线下填报留白
                "",  # 线下填报留白
                "",  # 专家人数/论证结论线下留白
                "",  # 线下填报留白
                "",  # 线下填报留白
                f"系统已留证 {patrol_cnt} 项次" if patrol_cnt else "0 项次",
                f"关键工序留证 {side_cnt} 项次" if side_cnt else "",
                f"{'、'.join(notice_docs)}（共 {len(notice_docs)} 份）" if notice_docs else "0 份",
                f"{'、'.join(suspend_docs)}（共 {len(suspend_docs)} 份）" if suspend_docs else "0 份",
                "",  # 双报告送达情况线下留白
                f"{_fmt_date(acc_nodes[0].submitted_at)}（已留证，结论线下手填）" if acc_nodes else "",
                f"已闭环 {closed_cnt} / {len(cat_nodes)} 项",
            ]
        )

    # ── 表 2：专项巡视检查记录明细（9 列）─────────────────────────────────
    patrol_rows: list[list[Any]] = []
    for n in nodes:
        nm = media_by_node.get(n.id, [])
        if not nm:
            continue
        if not (n.capture_mode == "P" or any(k in n.process_name for k in ("巡视", "监测", "巡测", "方案", "构造"))):
            continue
        docs = _node_docs(n.id)
        has_issue = n.has_defect or n.node_status in {"pending_rectify", "closed_rectified"}
        if n.node_status == "closed_rectified":
            verify_txt = n.rectify_note or "复查闭环"
        elif n.node_status == "pending_rectify":
            verify_txt = f"待整改复查（期限 {_fmt_date(n.rectify_deadline) or '待定'}）"
        else:
            verify_txt = "正常闭环，无需整改"
        patrol_rows.append(
            [
                len(patrol_rows) + 1,
                _fmt_date(n.submitted_at or n.created_time),
                f"{n.node_code} {n.process_name}（{n.site_part}）",
                f"对照专项方案核查：{n.process_name}",
                n.submit_note or "已留存现场实拍对照影像",
                (n.submit_note or "存在待整改问题") if has_issue else "未发现明显安全隐患",
                f"关联单据：{'、'.join(docs)}" if docs else "",
                verify_txt,
                _actor_label(n.submitted_by_user_id, nm[0].shooter_emp_no),
            ]
        )

    # ── 表 3：旁站监理记录明细（9 列，对照表 A.0.6）──────────────────────
    side_rows: list[list[Any]] = []
    for n in nodes:
        nm = media_by_node.get(n.id, [])
        if not nm:
            continue
        if not (n.capture_mode == "V" or any(k in n.process_name for k in ("旁站", "开挖", "搭设", "吊装", "拆"))):
            continue
        docs = _node_docs(n.id)
        side_rows.append(
            [
                len(side_rows) + 1,
                _fmt_date(n.submitted_at or n.created_time),
                "",  # 旁站起止时间线下留白
                f"{n.site_part} · {n.process_name}",
                "",  # 施工单位质检/安全员双签留白
                "部分工序待整改复查" if n.node_status == "pending_rectify" else "按已审批专项方案留证",
                (n.submit_note or "已发起隐患整改闭环")
                if (n.has_defect or n.node_status in {"pending_rectify", "closed_rectified"})
                else "过程受控",
                _actor_label(n.submitted_by_user_id, nm[0].shooter_emp_no),
                f"系统存证 {len(nm)} 份" + (f"；单据 {'、'.join(docs)}" if docs else ""),
            ]
        )

    # ── 表 4：隐患整改与报告台账（12 列；暂停令须由 SZ 签发）───────────────
    rectify_rows: list[list[Any]] = []
    for n in nodes:
        if not (n.has_defect or n.node_status in {"pending_rectify", "closed_rectified"}):
            continue
        nm = media_by_node.get(n.id, [])
        docs = _node_docs(n.id)
        suspend_doc = next((d for d in docs if d.upper().startswith("A.0.5")), None)
        notice_doc = next((d for d in docs if d.upper().startswith("A.0.3")), None)
        is_suspend = suspend_doc is not None
        issuer = _actor_label(n.submitted_by_user_id, nm[0].shooter_emp_no if nm else "")
        if is_suspend:
            issuer_txt = f"{issuer}（注：工程暂停令须由总监SZ签发）" if issuer else "工程暂停令须由总监SZ签发"
        else:
            issuer_txt = issuer
        rectify_rows.append(
            [
                len(rectify_rows) + 1,
                _fmt_date(n.submitted_at or n.created_time),
                "工程暂停令（须由SZ签发）" if is_suspend else "监理通知单（A.0.3）",
                suspend_doc or notice_doc or (docs[0] if docs else ""),
                f"{n.site_part}：{n.submit_note or '现场隐患已留痕'}",
                "",  # 依据条款线下留白
                issuer_txt,
                _fmt_date(n.rectified_at) if n.rectified_at else "",
                (n.rectify_note or "已复查销项")
                if n.node_status == "closed_rectified"
                else f"待整改复查（期限 {_fmt_date(n.rectify_deadline) or '未设定'}）",
                "",  # 报告建设单位线下留白
                "",  # 报告住建主管部门线下留白
                f"关联已固化证据 {len(nm)} 份",
            ]
        )

    # ── 表 5：危大工程验收记录表（11 列；03 验收阶段）──────────────────────
    acceptance_rows: list[list[Any]] = []
    for n in nodes:
        if n.stage_code != "03":
            continue
        nm = media_by_node.get(n.id, [])
        if not nm:
            continue
        docs = _node_docs(n.id)
        acceptance_rows.append(
            [
                len(acceptance_rows) + 1,
                _fmt_date(n.submitted_at or n.created_time),
                f"{n.category_code} {CATEGORY_CODES.get(n.category_code, '')} · {n.site_part}",
                "",  # 验收组织单位线下留白
                "",  # 参验人员线下留白
                f"{n.process_name}" + (f"（{n.submit_note}）" if n.submit_note else ""),
                "",  # 验收结论线下留白
                "",  # 施工单位项目技术负责人签字留白
                "",  # 总监理工程师签字留白
                "已现场留证（举牌标识情况以翻拍/影像复核）",
                f"关联单据：{'、'.join(docs) if docs else '无'}；03验收阶段享5年云端加保",
            ]
        )

    return header, {
        "summary": summary_rows,
        "patrol": patrol_rows,
        "side_station": side_rows,
        "rectify": rectify_rows,
        "acceptance": acceptance_rows,
    }


def _write_statutory_sheet(
    ws: Any,
    title: str,
    header_info: dict[str, str],
    columns: tuple[str, ...],
    rows: list[list[Any]],
) -> None:
    ws.title = title[:31]
    ws.cell(row=1, column=1, value=sanitize_excel_cell(title)).font = _TITLE_FONT

    # 10 项通用表头块（分两行 5 组展示）
    header_items = list(header_info.items())
    for i, (k, v) in enumerate(header_items[:5]):
        ws.cell(row=2, column=i * 2 + 1, value=sanitize_excel_cell(k)).font = _HEADER_FONT
        ws.cell(row=2, column=i * 2 + 2, value=sanitize_excel_cell(v))
    for i, (k, v) in enumerate(header_items[5:10]):
        ws.cell(row=3, column=i * 2 + 1, value=sanitize_excel_cell(k)).font = _HEADER_FONT
        ws.cell(row=3, column=i * 2 + 2, value=sanitize_excel_cell(v))

    col_row = 5
    for col_idx, col_name in enumerate(columns, start=1):
        cell = ws.cell(row=col_row, column=col_idx, value=sanitize_excel_cell(col_name))
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row_offset, row_values in enumerate(rows, start=1):
        target_row = col_row + row_offset
        for col_idx, val in enumerate(row_values, start=1):
            ws.cell(row=target_row, column=col_idx, value=sanitize_excel_cell(val))


def render_statutory_ledger_xlsx(
    header_info: dict[str, str],
    tables: dict[str, list[list[Any]]],
) -> bytes:
    """渲染 5-Sheet 法定履约台账 .xlsx 字节流（18 / 9 / 9 / 12 / 11 列）。"""
    wb = Workbook()
    ws1 = wb.active
    _write_statutory_sheet(ws1, "1.危大工程监理履约总表", header_info, SHEET1_HEADERS, tables.get("summary", []))
    _write_statutory_sheet(wb.create_sheet(), "2.专项巡视检查记录明细", header_info, SHEET2_HEADERS, tables.get("patrol", []))
    _write_statutory_sheet(wb.create_sheet(), "3.旁站监理记录明细(表A.0.6)", header_info, SHEET3_HEADERS, tables.get("side_station", []))
    _write_statutory_sheet(wb.create_sheet(), "4.隐患整改与报告台账", header_info, SHEET4_HEADERS, tables.get("rectify", []))
    _write_statutory_sheet(wb.create_sheet(), "5.危大工程验收记录表", header_info, SHEET5_HEADERS, tables.get("acceptance", []))
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_archive_index_data(
    project: BizProjectModel,
    nodes_by_id: dict[int, BizProjectNodeModel],
    media_list: list[BizEvidenceMediaModel],
    tampered_ids: set[int] | None = None,
) -> tuple[list[list[Any]], list[list[Any]]]:
    """构建 99_竣工归档总索引 双总表数据。

    T-0015 #23.② 硬约束：《单类危大专项证据分表》的 hazardClosedCount 必须按
    project_node_id 去重统计，严禁按媒体文件数量重复累加。
    """
    tampered = tampered_ids or set()
    master_rows: list[list[Any]] = []
    for idx, m in enumerate(media_list, start=1):
        node = nodes_by_id.get(m.project_node_id) if m.project_node_id is not None else None
        ret = evaluate_media_retention(m, project, node)
        is_t = m.id in tampered or m.integrity_status == "tampered"
        master_rows.append(
            [
                idx,
                category_display_name(m.category_code),
                f"{m.stage_code}_{STAGE_NAMES.get(m.stage_code, '')}",
                m.node_code,
                m.capture_mode,
                m.media_kind,
                m.site_location_desc or (node.site_part if node else ""),
                m.core_risk_brief,
                m.related_doc_nos,
                m.shooter_emp_no,
                m.uploader_emp_no,
                m.media_guid,
                m.sha256,
                ret.retention_class,
                "篡改异常阻断" if is_t else "校验一致",
                m.storage_path,
            ]
        )

    cat_keys = sorted({m.category_code for m in media_list})
    special_rows: list[list[Any]] = []
    for cat in cat_keys:
        cat_media = [m for m in media_list if m.category_code == cat]
        node_ids = {m.project_node_id for m in cat_media if m.project_node_id is not None}
        photo_cnt = sum(1 for m in cat_media if m.media_kind == "photo")
        video_cnt = sum(1 for m in cat_media if m.media_kind == "video")
        paper_cnt = sum(1 for m in cat_media if m.media_kind == "paper")
        # T-0015 #23.②：严格按 project_node_id 去重统计隐患已销项节点数
        closed_hazard_node_ids = {
            m.project_node_id
            for m in cat_media
            if m.project_node_id is not None
            and m.project_node_id in nodes_by_id
            and nodes_by_id[m.project_node_id].node_status == "closed_rectified"
        }
        tampered_cnt = sum(1 for m in cat_media if m.id in tampered or m.integrity_status == "tampered")
        note = "非清单专项（不计入节点完整度分母）" if cat == NON_LIST_CATEGORY_CODE else "按 project_node_id 去重统计隐患销项"
        special_rows.append(
            [
                category_display_name(cat),
                len(node_ids),
                photo_cnt,
                video_cnt,
                paper_cnt,
                len(closed_hazard_node_ids),
                tampered_cnt,
                note,
            ]
        )

    return master_rows, special_rows


def _render_simple_table_xlsx(sheet_title: str, headers: tuple[str, ...], rows: list[list[Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    for col_idx, col_name in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=sanitize_excel_cell(col_name))
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row_offset, row_values in enumerate(rows, start=2):
        for col_idx, val in enumerate(row_values, start=1):
            ws.cell(row=row_offset, column=col_idx, value=sanitize_excel_cell(val))
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def render_master_index_xlsx(project: BizProjectModel, master_rows: list[list[Any]]) -> bytes:
    return _render_simple_table_xlsx(f"完整索引_{project.project_code}", MASTER_INDEX_HEADERS, master_rows)


def render_category_special_index_xlsx(project: BizProjectModel, special_rows: list[list[Any]]) -> bytes:
    return _render_simple_table_xlsx(f"专项分表_{project.project_code}", SPECIAL_INDEX_HEADERS, special_rows)
