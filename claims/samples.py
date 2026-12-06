import json
from dataclasses import dataclass
from pathlib import Path

from claims.documents import read_pages
from claims.review import Review, review
from claims.schema import Document, Extraction

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


@dataclass(frozen=True)
class Sample:
    id: str
    title: str
    expected: tuple[str, ...]


def list_samples() -> dict[str, Sample]:
    raw = json.loads((SAMPLES / "cases.json").read_text(encoding="utf-8"))
    return {
        row["id"]: Sample(row["id"], row["title"], tuple(row["expected"]))
        for row in raw
    }


def sample_pages(sample: Sample) -> dict[Document, tuple[str, ...]]:
    folder = SAMPLES / sample.id
    pages: dict[Document, tuple[str, ...]] = {
        "report": read_pages((folder / "report.pdf").read_bytes()),
    }
    policy = folder / "policy.pdf"
    if policy.exists():
        pages["policy"] = read_pages(policy.read_bytes())
    return pages


def sample_extraction(sample: Sample) -> Extraction:
    path = SAMPLES / sample.id / "extraction.json"
    return Extraction.model_validate_json(path.read_text(encoding="utf-8"))


def review_sample(sample: Sample) -> Review:
    return review(sample_pages(sample), sample_extraction(sample))
