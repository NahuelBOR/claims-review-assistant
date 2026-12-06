import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"


def main():
    cases = json.loads((SAMPLES / "cases.json").read_text(encoding="utf-8"))
    for case in cases:
        folder = SAMPLES / case["id"]
        folder.mkdir(exist_ok=True)
        for kind in ("report", "policy"):
            lines = case[kind]
            if lines is None:
                continue
            pdf = canvas.Canvas(str(folder / f"{kind}.pdf"), pagesize=A4, invariant=1)
            pdf.setTitle(f"{lines[0]} | Documento ficticio")
            pdf.setFont("Helvetica-Bold", 11)
            pdf.drawString(52, 786, "DOCUMENTO FICTICIO | DEMO")
            pdf.setFont("Helvetica-Bold", 23)
            pdf.drawString(52, 727, lines[0])
            pdf.line(52, 704, 540, 704)
            text = pdf.beginText(52, 663)
            text.setFont("Helvetica", 12)
            text.setLeading(28)
            for line in lines[1:]:
                text.textLine(line)
            pdf.drawText(text)
            pdf.save()


if __name__ == "__main__":
    main()
