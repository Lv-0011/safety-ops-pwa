"""服务端 PDF：作业票 / JSA。

用 reportlab 的 CID 字体 STSong-Light，不依赖系统字体文件，
在 python:slim 镜像里也能正常输出中文。
"""
from datetime import datetime
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (
    Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
)

FONT = "STSong-Light"
_font_ready = False


def _ensure_font():
    global _font_ready
    if not _font_ready:
        pdfmetrics.registerFont(UnicodeCIDFont(FONT))
        _font_ready = True


NAVY = colors.HexColor("#0F3D63")
LIGHT = colors.HexColor("#E8EEF5")
GREY = colors.HexColor("#6B7A8B")
LINE = colors.HexColor("#C8D3DE")
RED = colors.HexColor("#C0392B")

TYPE_CN = {
    "hot_work": "动火作业", "confined_space": "受限空间作业", "work_at_height": "高处作业",
    "temporary_power": "临时用电作业", "lifting": "吊装作业", "excavation": "动土作业",
    "road_closure": "断路作业", "blind": "盲板抽堵作业",
}
RISK_CN = {"low": "低风险", "medium": "中风险", "high": "高风险", "critical": "重大风险"}
HZ_CN = {"general": "一般隐患", "major": "较大隐患", "critical": "重大隐患"}


def _styles():
    base = dict(fontName=FONT, wordWrap="CJK")
    return {
        "title": ParagraphStyle("title", fontSize=20, leading=26, alignment=TA_CENTER, spaceAfter=2, **base),
        "sub": ParagraphStyle("sub", fontSize=9, leading=12, alignment=TA_CENTER, textColor=GREY, **base),
        "h": ParagraphStyle("h", fontSize=11, leading=16, spaceBefore=8, spaceAfter=4, textColor=NAVY, **base),
        "body": ParagraphStyle("body", fontSize=9.5, leading=14, **base),
        "cell": ParagraphStyle("cell", fontSize=9, leading=13, **base),
        "small": ParagraphStyle("small", fontSize=8, leading=11, textColor=GREY, **base),
    }


def _header(story, s, doc_title, doc_no, right_note=""):
    story.append(Paragraph("安全作业通 SafetyOps　|　作业安全管理系统", s["sub"]))
    story.append(Paragraph(doc_title, s["title"]))
    meta = f"编号：{doc_no or '—'}"
    if right_note:
        meta += f"　　{right_note}"
    story.append(Paragraph(meta, s["sub"]))
    story.append(Spacer(1, 4 * mm))


def _info_table(rows, s, widths=(32 * mm, 55 * mm, 32 * mm, 55 * mm)):
    data = []
    for i in range(0, len(rows), 2):
        pair = rows[i:i + 2]
        line = []
        for label, value in pair:
            line += [Paragraph(f"<b>{label}</b>", s["cell"]), Paragraph(value or "—", s["cell"])]
        while len(line) < 4:
            line += ["", ""]
        data.append(line)
    table = Table(data, colWidths=list(widths))
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("BACKGROUND", (0, 0), (0, -1), LIGHT),
        ("BACKGROUND", (2, 0), (2, -1), LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def _grid_table(headers, rows, s, widths):
    data = [[Paragraph(f"<b>{h}</b>", s["cell"]) for h in headers]]
    for r in rows:
        data.append([Paragraph(str(c), s["cell"]) for c in r])
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def _signature_block(story, s, signatures):
    """签名区：有图贴图，没有留空签名框。"""
    story.append(Paragraph("签字确认", s["h"]))
    cells = []
    for sig in signatures:
        inner = [Paragraph(f"<b>{sig['role']}</b>　{sig['name']}", s["cell"]), Spacer(1, 2)]
        path = sig.get("path")
        if path and Path(path).exists():
            try:
                inner.append(Image(str(path), width=42 * mm, height=13 * mm, kind="proportional"))
            except Exception:
                inner.append(Paragraph("（签名图读取失败）", s["small"]))
        else:
            inner.append(Spacer(1, 14 * mm))
        inner.append(Paragraph(f"签字时间：{sig.get('at', '—')}", s["small"]))
        cells.append(inner)

    if not cells:
        return
    table = Table([cells], colWidths=[174 * mm / len(cells)] * len(cells))
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, NAVY),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(table)


def _footer(canvas, doc, doc_no):
    canvas.saveState()
    canvas.setFont(FONT, 7.5)
    canvas.setFillColor(GREY)
    canvas.drawString(18 * mm, 12 * mm, f"由 安全作业通 SafetyOps 生成　{doc_no or ''}")
    canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"打印时间 {datetime.now():%Y-%m-%d %H:%M}　第 {doc.page} 页")
    canvas.restoreState()


def permit_pdf(permit, signatures=None) -> bytes:
    _ensure_font()
    s = _styles()
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=20 * mm,
        title=f"作业票 {permit.ptw_no or ''}", author="SafetyOps",
    )
    story = []
    _header(story, s, f"{TYPE_CN.get(permit.ptype, '特殊作业')}票", permit.ptw_no,
            f"状态：{ {'pending': '待审批', 'approved': '已批准', 'active': '作业中', 'closed': '已关闭', 'rejected': '已驳回'}.get(permit.status, permit.status) }")

    story.append(_info_table([
        ("作业类型", TYPE_CN.get(permit.ptype, permit.ptype)),
        ("作业区域", permit.area or "—"),
        ("作业内容", permit.title),
        ("监护人", permit.guardian or "—"),
        ("申请人", permit.applicant or "—"),
        ("有效期限", f"{permit.valid_from:%Y-%m-%d %H:%M} 至 {permit.valid_to:%Y-%m-%d %H:%M}"
         if permit.valid_from and permit.valid_to else "—"),
    ], s), )

    gas = permit.gas_test or {}
    if gas:
        story.append(Paragraph("气体检测", s["h"]))
        story.append(_grid_table(
            ["氧含量 (%)", "可燃气体 (%LEL)", "硫化氢 (ppm)", "一氧化碳 (ppm)", "检测时间"],
            [[gas.get("o2", "—"), gas.get("lel", "—"), gas.get("h2s", "—"), gas.get("co", "—"),
              (gas.get("at") or "—").replace("T", " ")]],
            s, [30 * mm, 36 * mm, 32 * mm, 34 * mm, 42 * mm],
        ))

    checklist = permit.checklist or []
    if checklist:
        story.append(Paragraph("安全措施确认", s["h"]))
        story.append(_grid_table(
            ["序号", "安全措施", "确认", "确认人"],
            [[i + 1, c.get("item", ""), "是" if c.get("checked") else "否", c.get("by") or "—"]
             for i, c in enumerate(checklist)],
            s, [14 * mm, 106 * mm, 20 * mm, 34 * mm],
        ))

    approvals = permit.approvals or []
    if approvals:
        story.append(Paragraph("审批记录", s["h"]))
        story.append(_grid_table(
            ["环节", "审批人", "结果", "时间", "意见"],
            [[a.get("role", ""), a.get("name", ""),
              {"approve": "同意", "activate": "确认开工", "close": "关闭", "reject": "驳回"}.get(a.get("result"), a.get("result", "")),
              (a.get("at") or "").replace("T", " "), a.get("comment") or ""] for a in approvals],
            s, [30 * mm, 26 * mm, 22 * mm, 42 * mm, 54 * mm],
        ))

    if signatures:
        story.append(Spacer(1, 5 * mm))
        _signature_block(story, s, signatures)

    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(
        "本票一式两份，作业现场留存一份，安全管理部门归档一份，保存期限不少于一年。"
        "作业条件发生变化时须重新办理。", s["small"]))

    doc.build(story, onFirstPage=lambda c, d: _footer(c, d, permit.ptw_no),
              onLaterPages=lambda c, d: _footer(c, d, permit.ptw_no))
    return buf.getvalue()


def jsa_pdf(jsa, signatures=None) -> bytes:
    _ensure_font()
    s = _styles()
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=20 * mm,
        title=f"JSA {jsa.code or ''}", author="SafetyOps",
    )
    story = []
    _header(story, s, "作业前风险分析（JSA）", jsa.code,
            f"风险等级：{RISK_CN.get(jsa.risk_level, jsa.risk_level)}")

    story.append(_info_table([
        ("作业任务", jsa.task_name),
        ("作业区域", jsa.area or "—"),
        ("作业日期", jsa.work_date.strftime("%Y-%m-%d") if jsa.work_date else "—"),
        ("编制人", jsa.created_by or "—"),
        ("审批人", jsa.approved_by or "—"),
        ("状态", {"draft": "草稿", "submitted": "待审批", "approved": "已批准"}.get(jsa.status, jsa.status)),
    ], s))

    steps = jsa.steps or []
    if steps:
        story.append(Paragraph("风险分析明细", s["h"]))
        rows = []
        for st in steps:
            score = ""
            try:
                score = int(st.get("likelihood", 0)) * int(st.get("severity", 0))
            except (TypeError, ValueError):
                score = "—"
            rows.append([st.get("seq", ""), st.get("step", ""), st.get("hazard", ""),
                         st.get("consequence", ""), f"{st.get('likelihood', '')}×{st.get('severity', '')}={score}",
                         st.get("controls", "")])
        story.append(_grid_table(
            ["步", "作业步骤", "危害因素", "可能后果", "L×S", "控制措施"],
            rows, s, [10 * mm, 38 * mm, 30 * mm, 26 * mm, 20 * mm, 50 * mm],
        ))

    if signatures:
        story.append(Spacer(1, 5 * mm))
        _signature_block(story, s, signatures)

    doc.build(story, onFirstPage=lambda c, d: _footer(c, d, jsa.code),
              onLaterPages=lambda c, d: _footer(c, d, jsa.code))
    return buf.getvalue()