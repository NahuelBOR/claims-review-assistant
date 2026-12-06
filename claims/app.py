import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from claims.documents import MAX_BYTES, DocumentError, read_pages
from claims.extractors import ExtractionError, extract_live
from claims.review import DOCUMENT_LABELS, FIELD_LABELS, Review, review
from claims.samples import SAMPLES, list_samples, review_sample
from claims.schema import Document

ROOT = Path(__file__).resolve().parent
app = FastAPI(title="Claims Review Assistant")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")
samples = list_samples()


def uploads_enabled() -> bool:
    return os.getenv("CLAIMS_ENABLE_UPLOADS") == "1"


def render(
    request: Request,
    *,
    result: Review | None = None,
    selected: str | None = None,
    error: str | None = None,
    status: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "samples": samples.values(),
            "selected": samples.get(selected or ""),
            "result": result,
            "error": error,
            "upload_enabled": uploads_enabled(),
            "field_labels": FIELD_LABELS,
            "document_labels": DOCUMENT_LABELS,
        },
        status_code=status,
    )


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return render(request, result=review_sample(samples["complete"]), selected="complete")


@app.get("/cases/{case_id}", response_class=HTMLResponse)
def show_case(case_id: str, request: Request) -> HTMLResponse:
    sample = samples.get(case_id)
    if sample is None:
        raise HTTPException(404, "Expediente no disponible")
    return render(request, result=review_sample(sample), selected=case_id)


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
