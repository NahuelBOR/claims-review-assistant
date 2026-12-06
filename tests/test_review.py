import httpx

import pytest

from claims import extractors
from claims.documents import DocumentError, read_pages
from claims.review import review
from claims.samples import list_samples, review_sample, sample_extraction, sample_pages
from claims.schema import Extraction, Observation


@pytest.mark.parametrize("sample", list_samples().values(), ids=lambda sample: sample.id)
def test_sample_findings(sample):
    result = review_sample(sample)
    assert tuple(finding.code for finding in result.findings) == sample.expected
    assert result.observations


def test_mismatch_carries_both_sources():
    finding, = review_sample(list_samples()["plate-mismatch"]).findings
    assert {item.value for item in finding.evidence} == {"AB 123 CD", "AB 128 CD"}
    assert {item.document for item in finding.evidence} == {"report", "policy"}


@pytest.mark.parametrize("change", [
    {"page": 2},
    {"quote": "Patente: ZZ 999 ZZ"},
    {"value": "ZZ 999 ZZ"},
    {"value": "AB 123"},
])
def test_unverified_evidence_is_excluded(change):
    sample = list_samples()["complete"]
    extraction = sample_extraction(sample)
    original = next(item for item in extraction.observations if item.field == "plate")
    changed = original.model_copy(update=change)
    result = review(sample_pages(sample), Extraction(observations=[changed]))
    assert not result.observations
    assert "unverified_evidence" in {item.code for item in result.findings}


def test_ambiguity_retains_both_values():
    pages = {"report": ("Patente: AB 123 CD\nPatente: AB 128 CD",)}
    values = ["AB 123 CD", "AB 128 CD"]
    extraction = Extraction(observations=[
        Observation(field="plate", document="report", page=1, value=value, quote=f"Patente: {value}")
        for value in values
    ])
    result = review(pages, extraction)
    finding = next(item for item in result.findings if item.code == "ambiguous_report_plate")
    assert [item.value for item in finding.evidence] == values


def test_non_pdf_is_rejected():
    with pytest.raises(DocumentError, match="PDF"):
        read_pages(b"Not a PDF")


def test_live_api_contract(monkeypatch):
    def post(url, *, headers, json, timeout):
        assert url == "https://openrouter.ai/api/v1/chat/completions"
        assert headers["Authorization"] == "Bearer test-key"
        assert json["model"] == "particle-ai/particle-1:free"
        assert json["provider"] == {"require_parameters": True, "allow_fallbacks": False}
        schema = json["response_format"]["json_schema"]
        assert schema["strict"] is True
        assert schema["schema"] == Extraction.model_json_schema()
        assert '"page": 1' in json["messages"][1]["content"]
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"finish_reason": "stop", "message": {"content": '{"observations": []}'}}],
        })

    monkeypatch.setattr(extractors.httpx, "post", post)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    assert extractors.extract_live({"report": ("Parte de ejemplo",)}) == Extraction(observations=[])


@pytest.mark.parametrize("status, match", [(401, "credencial"), (429, "limitó")])
def test_openrouter_failure(monkeypatch, status, match):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr(
        extractors.httpx, "post",
        lambda url, **kwargs: httpx.Response(status, request=httpx.Request("POST", url)),
    )
    with pytest.raises(extractors.ExtractionError, match=match):
        extractors.extract_live({"report": ("Parte de ejemplo",)})


def test_live_api_requires_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(extractors.ExtractionError, match="OPENROUTER_API_KEY"):
        extractors.extract_live({"report": ("Parte de ejemplo",)})
