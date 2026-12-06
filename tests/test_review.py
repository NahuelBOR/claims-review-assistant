from unittest.mock import MagicMock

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
    response = MagicMock(status="completed", output_parsed=Extraction(observations=[]))
    client = MagicMock()
    call = client.return_value.__enter__.return_value.responses.parse
    call.return_value = response
    monkeypatch.setattr(extractors, "OpenAI", client)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert extractors.extract_live({"report": ("Parte de ejemplo",)}) == response.output_parsed
    assert call.call_args.kwargs["text_format"] is Extraction
    assert call.call_args.kwargs["store"] is False
    assert '"page": 1' in call.call_args.kwargs["input"]


def test_live_api_requires_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(extractors.ExtractionError, match="OPENAI_API_KEY"):
        extractors.extract_live({"report": ("Parte de ejemplo",)})
