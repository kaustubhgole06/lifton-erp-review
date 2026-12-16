from io import BytesIO
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import (
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)

from .services import IST


def download(content, kind, name):
    mime = {
        "pdf": "application/pdf",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "jpg": "image/jpeg",
    }
    response = HttpResponse(content, content_type=mime[kind])
    response["Content-Disposition"] = f'attachment; filename="{name}.{kind}"'
    response["Cache-Control"] = "private, no-store"
    return response


def export(title, rows, filters, kind="pdf", notes=()):
    meta = timezone.now().astimezone(IST).strftime("Generated %d %b %Y %H:%M IST")
    criteria = "Filters · " + (
        " | ".join(
            f"{k}={v}"
            for k, v in filters.items()
            if v and k not in ["format", "page", "download"]
        )
        or "All"
    )
    data = (
        [list(rows[0])] + [list(row.values()) for row in rows]
        if rows
        else [["No matching records"]]
    )
    out = BytesIO()
    if kind == "xlsx":
        book = Workbook()
        sheet = book.active
        for row in [[title], [meta], [criteria], *data]:
            sheet.append(
                [
                    (
                        "'" + v
                        if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                        else v
                    )
                    for v in row
                ]
            )
        sheet.freeze_panes = "A5"
        for col in "ABCDEFGHIJKLMNO":
            sheet.column_dimensions[col].width = 24
        book.save(out)
    else:
        styles = getSampleStyleSheet()
        small = styles["BodyText"]
        small.fontSize = 8
        small.leading = 11

        def para(v):
            return Paragraph(escape(str(v)).replace("\n", "<br/>"), small)

        story = [
            Paragraph("LIFTON   /   " + escape(title), styles["Heading1"]),
            para(meta),
            para(criteria),
            Spacer(1, 14),
        ]
        table = LongTable(
            [[para(x) for x in row] for row in data],
            colWidths=[750 / len(data[0])] * len(data[0]),
            repeatRows=1,
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#bed4fa")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.lightgrey),
                ]
            )
        )
        story.extend([table, Spacer(1, 12), *[para(x) for x in notes]])
        SimpleDocTemplate(
            out,
            pagesize=landscape(A4),
            leftMargin=36,
            rightMargin=36,
            topMargin=35,
            bottomMargin=35,
        ).build(story)
    return download(out.getvalue(), kind, "Lifton-Sales")


def quotation(q):
    x = q.snapshot
    rows = [
        {
            "Lift": line["lift_type__name"],
            "Quantity": line["quantity"],
            "Specification": line["specification"],
        }
        for line in x["lines"]
    ]
    return export(
        "Development quotation · " + q.code,
        rows,
        {"Customer": x["customer"], "Project": x["project"], "Site": x["site"]},
        notes=[
            f"Revision {q.revision} | {q.date} | Valid through {q.validity} | {q.status}",
            x["requirements"],
            f"Quoted amount: {q.amount}",
            q.terms,
            q.remarks,
            "DEVELOPMENT TEMPLATE · For internal review only.",
        ],
    )
