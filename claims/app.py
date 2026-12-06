import os
import re
import secrets
from collections.abc import Mapping
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from claims.decisions import ACTION_LABELS, Action, history, latest_by_finding, record
from claims.documents import MAX_BYTES, DocumentError, read_pages
from claims.extractors import ExtractionError, extract_live
from claims.pdf_report import render_review_pdf
from claims.review import CAR_PLATE_PATTERN, DOCUMENT_LABELS, FIELD_LABELS, Review, key_for, review
from claims.samples import SAMPLES, list_samples, review_sample
from claims.schema import Document

ROOT = Path(__file__).resolve().parent
COOKIE_NAME = "claims_review_browser"
TOKEN_PATTERN = re.compile(r"[0-9a-f]{32}")
app = FastAPI(title="Claims Review Assistant")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")
samples = list_samples()


def uploads_enabled() -> bool:
    return os.getenv("CLAIMS_ENABLE_UPLOADS") == "1"


def browser_id(request: Request) -> str | None:
    value = request.cookies.get(COOKIE_NAME, "")
    return value if TOKEN_PATTERN.fullmatch(value) else None


def render(
    request: Request,
    *,
    result: Review | None = None,
    selected: str | None = None,
    error: str | None = None,
    draft: Mapping[str, str | int | None] | None = None,
    status: int = 200,
) -> HTMLResponse:
    existing_browser = browser_id(request)
    session = (existing_browser or secrets.token_hex(16)) if selected else None
    decisions = history(existing_browser, selected) if existing_browser and selected and result and result.findings else []
    response = templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "samples": samples.values(),
            "selected": samples.get(selected or ""),
            "result": result,
            "error": error,
            "draft": draft,
            "upload_enabled": uploads_enabled(),
            "field_labels": FIELD_LABELS,
            "document_labels": DOCUMENT_LABELS,
            "action_labels": ACTION_LABELS,
            "decisions": decisions,
            "latest": latest_by_finding(decisions),
            "csrf": session,
            "submission_ids": [secrets.token_hex(16) for _ in result.findings] if session and result else [],
        },
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )
    if session and not existing_browser:
        response.set_cookie(
            COOKIE_NAME, session, httponly=True, samesite="strict",
            secure=request.url.scheme == "https", max_age=30 * 24 * 60 * 60,
        )
    return response


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return show_case("complete", request)


@app.get("/cases/{case_id}", response_class=HTMLResponse)
def show_case(case_id: str, request: Request) -> HTMLResponse:
    sample = samples.get(case_id)
    if sample is None:
        raise HTTPException(404, "Expediente no disponible")
    return render(request, result=review_sample(sample), selected=case_id)


@app.post("/cases/{case_id}/findings/{finding_index}/decisions", response_model=None)
def save_decision(
    request: Request,
    case_id: str,
    finding_index: int,
    action: Action = Form(...),
    reason: str = Form(..., max_length=600),
    csrf: str = Form(..., pattern=r"^[0-9a-f]{32}$"),
    submission_id: str = Form(..., pattern=r"^[0-9a-f]{32}$"),
    source_index: int | None = Form(None),
    corrected_value: str = Form("", max_length=500),
) -> HTMLResponse | RedirectResponse:
    session = browser_id(request)
    if not session or not secrets.compare_digest(session, csrf):
        raise HTTPException(403, "Volvé a abrir el expediente antes de guardar.")
    sample = samples.get(case_id)
    if sample is None:
        raise HTTPException(404, "Expediente no disponible")
    result = review_sample(sample)
    if not 0 <= finding_index < len(result.findings):
        raise HTTPException(404, "Hallazgo no disponible")
    finding = result.findings[finding_index]

    def invalid(message: str) -> HTMLResponse:
        return render(
            request, result=result, selected=case_id, status=422,
            error=message, draft={
                "index": finding_index, "action": action, "reason": reason,
                "corrected_value": corrected_value, "source_index": source_index,
            },
        )

    reason = reason.strip()
    if not reason:
        return invalid("Escribí un motivo para registrar la decisión.")

    observation = None
    reviewed_value = None
    if action != "request_documents":
        if source_index is None or not 0 <= source_index < len(finding.evidence):
            return invalid("Seleccioná el dato que querés revisar.")
        observation = finding.evidence[source_index]
        reviewed_value = observation.value
        if action == "correct":
            reviewed_value = corrected_value.strip()
            new_key = key_for(observation.field, reviewed_value)
            if not new_key or (
                observation.field == "plate"
                and not CAR_PLATE_PATTERN.fullmatch(str(new_key))
            ):
                return invalid("Ingresá un valor corregido válido para el dato seleccionado.")
            if new_key == key_for(observation.field, observation.value):
                return invalid("El valor coincide con el original. Elegí «Confirmar dato».")

    record(
        session, case_id, finding.code, finding.message, action,
        observation, reviewed_value, reason, submission_id,
    )
    target = request.url_for("show_case", case_id=case_id).include_query_params(saved="1")
    return RedirectResponse(f"{target}#decision-history", status_code=303)


@app.get("/cases/{case_id}/review.pdf")
def download_review(case_id: str, request: Request) -> Response:
    sample = samples.get(case_id)
    if sample is None:
        raise HTTPException(404, "Expediente no disponible")
    session = browser_id(request)
    result = review_sample(sample)
    decisions = history(session, case_id) if session and result.findings else []
    return Response(
        content=render_review_pdf(sample.title, result, decisions),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="revision-{case_id}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


@app.get("/cases/{case_id}/documents/{document}")
def show_document(case_id: str, document: Document) -> FileResponse:
    folder = samples.get(case_id)
    if folder is None:
        raise HTTPException(404, "Expediente no disponible")
    path = SAMPLES / folder.id / f"{document}.pdf"
    if not path.is_file():
        raise HTTPException(404, "Documento no disponible")
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline")


@app.post("/review", response_class=HTMLResponse)
def review_upload(
    request: Request,
    report: UploadFile = File(...),
    policy: UploadFile | None = File(None),
) -> HTMLResponse:
    if not uploads_enabled():
        raise HTTPException(404, "Carga de archivos deshabilitada")
    try:
        pages: dict[Document, tuple[str, ...]] = {
            "report": read_pages(report.file.read(MAX_BYTES + 1)),
        }
        if policy is not None and policy.filename:
            pages["policy"] = read_pages(policy.file.read(MAX_BYTES + 1))
        return render(request, result=review(pages, extract_live(pages)))
    except DocumentError as exc:
        return render(request, error=str(exc), status=422)
    except ExtractionError as exc:
        return render(request, error=str(exc), status=503)
