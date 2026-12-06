import re

import pytest
from fastapi.testclient import TestClient

from claims.app import app

CONFLICT = "/cases/plate-mismatch"
MISSING_POLICY = "/cases/missing-policy"


@pytest.fixture
def reviewer(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAIMS_REVIEW_DB", str(tmp_path / "reviews.sqlite3"))
    with TestClient(app) as client:
        yield client


def form_data(client, case=CONFLICT):
    text = client.get(case).text
    return {
        name: re.search(rf'name="{name}" value="([0-9a-f]{{32}})"', text).group(1)
        for name in ("csrf", "submission_id")
    }


def save(client, data, case=CONFLICT):
    return client.post(f"{case}/findings/0/decisions", data=data, follow_redirects=False)


def test_correction_preserves_source_on_reload_and_ignores_duplicate_posts(reviewer):
    payload = {
        **form_data(reviewer), "action": "correct", "source_index": 0,
        "corrected_value": "AB 128 CD", "reason": "Verifiqué contra la póliza ficticia.",
    }
    assert save(reviewer, payload).status_code == 303
    assert save(reviewer, payload).status_code == 303
    text = reviewer.get(CONFLICT).text
    assert text.count("Verifiqué contra la póliza ficticia.") == 1
    assert "Patente inconsistente entre parte y póliza." in text
    assert "<dt>Valor extraído</dt><dd>AB 123 CD</dd>" in text
    assert "<dt>Valor revisado</dt><dd>AB 128 CD</dd>" in text

    with TestClient(app) as other_browser:
        assert "Verifiqué contra la póliza ficticia." not in other_browser.get(CONFLICT).text


def test_confirmation_followed_by_correction_keeps_both_decisions(reviewer):
    first = {**form_data(reviewer), "action": "confirm", "source_index": 0, "reason": "Primera revisión."}
    second = {
        **form_data(reviewer), "action": "correct", "source_index": 0,
        "corrected_value": "AB128CD", "reason": "Segunda revisión.",
    }
    assert save(reviewer, first).status_code == 303
    assert save(reviewer, second).status_code == 303
    text = reviewer.get(CONFLICT).text
    assert text.index("Segunda revisión.") < text.index("Primera revisión.")
    assert "Dato confirmado" in text
    assert "Corrección registrada" in text


def test_request_documents_does_not_require_an_observation(reviewer):
    data = {
        **form_data(reviewer, MISSING_POLICY), "action": "request_documents",
        "reason": "Pedir una copia de la póliza.",
    }
    assert save(reviewer, data, MISSING_POLICY).status_code == 303
    page = reviewer.get(MISSING_POLICY).text
    assert "Documentación solicitada" in page
    assert "Pedir una copia de la póliza." in page
    assert "Valor revisado" not in page


def test_invalid_correction_keeps_user_draft(reviewer):
    data = {
        **form_data(reviewer), "action": "correct", "source_index": 0,
        "corrected_value": "AB 12", "reason": "Revisión en curso.",
    }
    response = save(reviewer, data)
    assert response.status_code == 422
    assert 'value="AB 12"' in response.text
    assert "Revisión en curso." in response.text
    assert "Todavía no hay decisiones registradas." in reviewer.get(CONFLICT).text


def test_random_session_cannot_write_to_another_history(reviewer):
    data = {**form_data(reviewer), "action": "confirm", "source_index": 0, "reason": "No autorizado."}
    with TestClient(app) as other_browser:
        form_data(other_browser)
        assert save(other_browser, data).status_code == 403
    assert "No autorizado." not in reviewer.get(CONFLICT).text



def report_text(response):
    from io import BytesIO

    from pypdf import PdfReader

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    reader = PdfReader(BytesIO(response.content))
    return "\n".join(page.extract_text() for page in reader.pages)


def test_download_preserves_values_and_is_private_to_the_browser(reviewer):
    payload = {
        **form_data(reviewer), "action": "correct", "source_index": 0,
        "corrected_value": "AB 128 CD", "reason": "Verifiqué el parte <ficticio> & la póliza.",
    }
    assert save(reviewer, payload).status_code == 303
    response = reviewer.get(CONFLICT + "/review.pdf")
    text = report_text(response)
    assert response.headers["content-disposition"] == 'attachment; filename="revision-plate-mismatch.pdf"'
    assert response.headers["cache-control"] == "private, no-store"
    assert "Valor extraído: AB 123 CD" in text
    assert "Valor revisado: AB 128 CD" in text
    assert "Parte, pág. 1: Patente: AB 123 CD" in text
    assert "Verifiqué el parte <ficticio> & la póliza." in text
    assert "Sin pendientes de revisión." in text
    with TestClient(app) as other_browser:
        anonymous_text = report_text(other_browser.get(CONFLICT + "/review.pdf"))
        assert "Verifiqué el parte" not in anonymous_text
        assert "Pendiente de revisión" in anonymous_text


def test_document_request_stays_pending_in_export(reviewer):
    payload = {
        **form_data(reviewer, MISSING_POLICY), "action": "request_documents",
        "reason": "Adjuntar copia de la póliza.",
    }
    assert save(reviewer, payload, MISSING_POLICY).status_code == 303
    text = report_text(reviewer.get(MISSING_POLICY + "/review.pdf"))
    assert "Pendientes: 1" in text
    assert "Pedido registrado: Adjuntar copia de la póliza." in text
    assert reviewer.get("/cases/unknown/review.pdf").status_code == 404
