from io import BytesIO
from re import compile
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate

from claims.decisions import ACTION_LABELS, Decision, latest_by_finding
from claims.review import DOCUMENT_LABELS, FIELD_LABELS, Review
from claims.schema import Observation

INK = colors.HexColor("#152c32")
MUTED = colors.HexColor("#4b626a")
ACCENT = colors.HexColor("#096760")
LINE = colors.HexColor("#dce6e8")
MARGIN = 48
XML_CONTROLS = compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

BODY = ParagraphStyle("Body", fontName="Helvetica", fontSize=10, leading=15, textColor=INK, spaceAfter=5)
TITLE = ParagraphStyle(
    "Title", parent=BODY, fontName="Helvetica-Bold", fontSize=24, leading=29, spaceAfter=8, keepWithNext=True,
)
SECTION = ParagraphStyle(
    "Section", parent=BODY, fontName="Helvetica-Bold", fontSize=14, leading=19,
    textColor=ACCENT, spaceBefore=16, spaceAfter=6, keepWithNext=True,
)
ENTRY = ParagraphStyle(
    "Entry", parent=BODY, fontName="Helvetica-Bold", spaceBefore=6, keepWithNext=True,
)
DETAIL = ParagraphStyle("Detail", parent=BODY, fontSize=9, leading=13, textColor=MUTED)
FACT = ParagraphStyle("Fact", parent=ENTRY, fontSize=9, leading=12, spaceBefore=3, spaceAfter=0)
FACT_SOURCE = ParagraphStyle("Fact source", parent=DETAIL, leading=12, spaceAfter=2)


def paragraph(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    safe = escape(XML_CONTROLS.sub("", text)).replace("\n", "<br/>")
    return Paragraph(safe, style)


def source_reference(item: Observation) -> str:
    return f"{DOCUMENT_LABELS[item.document]}, pág. {item.page}"


def page_chrome(canvas, document):
    width, height = A4
    canvas.saveState()
    canvas.setFillColor(ACCENT)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawString(MARGIN, height - 39, "REVISIÓN DE SINIESTROS")
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN, height - 47, width - MARGIN, height - 47)
    canvas.line(MARGIN, 39, width - MARGIN, 39)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 9)
    canvas.drawString(MARGIN, 25, "Expediente ficticio")
    canvas.drawRightString(width - MARGIN, 25, f"Página {document.page}")
    canvas.restoreState()


def render_review_pdf(title: str, result: Review, decisions: list[Decision]) -> bytes:
    latest = latest_by_finding(decisions)
    pending = [
        finding for finding in result.findings
        if finding.code not in latest or latest[finding.code].action == "request_documents"
    ]
    story = [
        paragraph(title, TITLE),
        paragraph("Informe de revisión humana. La decisión de cobertura queda a cargo del liquidador.", DETAIL),
        paragraph("Resumen", SECTION),
        paragraph(f"Hallazgos: {len(result.findings)} | Pendientes: {len(pending)} | Decisiones: {len(decisions)}"),
        paragraph("Hallazgos y evidencia", SECTION),
    ]

    if not result.findings:
        story.append(paragraph("Las verificaciones implementadas no encontraron discrepancias."))
    for finding in result.findings:
        current = latest.get(finding.code)
        status = ACTION_LABELS[current.action] if current else "Pendiente de revisión"
        story.append(paragraph(finding.message, ENTRY))
        story.append(paragraph(status, DETAIL))
        for item in finding.evidence:
            story.append(paragraph(f"{source_reference(item)}: {item.quote}"))

    story.append(paragraph("Pendientes", SECTION))
    if not pending:
        story.append(paragraph("Sin pendientes de revisión."))
    for finding in pending:
        story.append(paragraph(finding.message))
        current = latest.get(finding.code)
        if current:
            story.append(paragraph(f"Pedido registrado: {current.reason}", DETAIL))

    story.append(paragraph("Historial de decisiones", SECTION))
    if not decisions:
        story.append(paragraph("Todavía no hay decisiones registradas."))
    for decision in decisions:
        timestamp = decision.created_at.replace("T", " ").replace("Z", " UTC")
        entry = [
            paragraph(f"{ACTION_LABELS[decision.action]} | {timestamp}", ENTRY),
            paragraph(decision.finding_message),
        ]
        if decision.observation:
            item = decision.observation
            entry.extend([
                paragraph(f"Valor extraído: {item.value} | Valor revisado: {decision.reviewed_value}"),
                paragraph(f"{source_reference(item)}: {item.quote}", DETAIL),
            ])
        entry.append(paragraph(f"Motivo: {decision.reason}"))
        story.append(KeepTogether(entry))

    story.append(paragraph("Datos extraídos y fuentes", SECTION))
    if not result.observations:
        story.append(paragraph("No hay datos con evidencia verificable."))
    for item in result.observations:
        story.append(paragraph(f"{FIELD_LABELS[item.field]}: {item.value}", FACT))
        story.append(paragraph(f"{source_reference(item)}: {item.quote}", FACT_SOURCE))

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=65, bottomMargin=52, title=f"Revisión: {title}", author="Claims Review Assistant",
    )
    document.build(story, onFirstPage=page_chrome, onLaterPages=page_chrome)
    return buffer.getvalue()
