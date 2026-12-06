from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 12
MAX_TEXT = 40_000


class DocumentError(ValueError):
    pass


def read_pages(data: bytes) -> tuple[str, ...]:
    if len(data) > MAX_BYTES:
        raise DocumentError("El PDF supera el máximo de 5 MB.")
    if not data.startswith(b"%PDF-"):
        raise DocumentError("El archivo debe ser un PDF válido.")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise DocumentError("El PDF está protegido con contraseña.")
        if not 1 <= len(reader.pages) <= MAX_PAGES:
            raise DocumentError("El PDF debe tener entre 1 y 12 páginas.")
        pages = tuple((page.extract_text() or "").strip() for page in reader.pages)
    except (PyPdfError, OSError, RecursionError) as exc:
        raise DocumentError("No se pudo leer el PDF.") from exc
    if not any(pages):
        raise DocumentError("El PDF no tiene texto seleccionable. Hace falta OCR.")
    if sum(map(len, pages)) > MAX_TEXT:
        raise DocumentError("El PDF contiene demasiado texto para esta demo.")
    return pages
