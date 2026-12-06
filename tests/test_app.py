from fastapi.testclient import TestClient

from claims.app import app
from claims.samples import SAMPLES

client = TestClient(app)


def test_offline_dashboard(monkeypatch):
    monkeypatch.delenv("CLAIMS_ENABLE_UPLOADS", raising=False)
    response = client.get("/")
    assert response.status_code == 200
    assert "0 hallazgos" in response.text
    assert "extracción de ejemplo" in response.text
    assert 'type="file"' not in response.text


def test_conflicting_case_displays_source_links():
    response = client.get("/cases/plate-mismatch")
    assert response.status_code == 200
    assert "AB 123 CD" in response.text and "AB 128 CD" in response.text
    assert "/cases/plate-mismatch/documents/policy#page=1" in response.text
    assert client.get("/cases/plate-mismatch/documents/policy").content.startswith(b"%PDF-")


def test_missing_policy_and_unknown_case():
    assert "Falta el documento: Póliza." in client.get("/cases/missing-policy").text
    assert client.get("/cases/missing-policy/documents/policy").status_code == 404
    assert client.get("/cases/no-such-case").status_code == 404


def test_upload_disabled_by_default(monkeypatch):
    monkeypatch.delenv("CLAIMS_ENABLE_UPLOADS", raising=False)
    response = client.post("/review", files={"report": ("invalid.pdf", b"bad")})
    assert response.status_code == 404


def test_upload_rejects_invalid_file(monkeypatch):
    monkeypatch.setenv("CLAIMS_ENABLE_UPLOADS", "1")
    response = client.post("/review", files={"report": ("invalid.pdf", b"bad")})
    assert response.status_code == 422
    assert "El archivo debe ser un PDF válido." in response.text


def test_upload_without_api_key(monkeypatch):
    monkeypatch.setenv("CLAIMS_ENABLE_UPLOADS", "1")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    data = (SAMPLES / "complete" / "report.pdf").read_bytes()
    response = client.post("/review", files={"report": ("report.pdf", data)})
    assert response.status_code == 503
    assert "OPENROUTER_API_KEY" in response.text
