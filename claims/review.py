import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from claims.schema import Document, Extraction, Field, Observation

FIELD_LABELS = {
    "incident_date": "Fecha del siniestro",
    "policy_number": "Número de póliza",
    "plate": "Patente",
    "incident_description": "Descripción del incidente",
    "coverage_start": "Inicio de vigencia",
    "coverage_end": "Fin de vigencia",
}
DOCUMENT_LABELS = {"report": "Parte", "policy": "Póliza"}
REQUIRED: dict[Document, tuple[Field, ...]] = {
    "report": ("incident_date", "policy_number", "plate", "incident_description"),
    "policy": ("policy_number", "plate", "coverage_start", "coverage_end"),
}
DATE_FIELDS = {"incident_date", "coverage_start", "coverage_end"}
CAR_PLATE_PATTERN = re.compile(r"(?:[A-Z]{3}\d{3}|[A-Z]{2}\d{3}[A-Z]{2})")
DATE_PATTERN = r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b"


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    evidence: tuple[Observation, ...] = ()


@dataclass(frozen=True)
class Review:
    observations: tuple[Observation, ...]
    findings: tuple[Finding, ...]


def normalize_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def parse_date(value: str) -> date | None:
    value = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value)
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError:
        return None


def key_for(field: Field, value: str) -> str | date | None:
    if field in DATE_FIELDS:
        return parse_date(value)
    if field in {"plate", "policy_number"}:
        return re.sub(r"[\s-]+", "", value).upper()
    return normalize_text(value).casefold()


def supports(observation: Observation, pages: dict[Document, tuple[str, ...]]) -> bool:
    source = pages.get(observation.document, ())
    if not 1 <= observation.page <= len(source):
        return False
    quote = normalize_text(observation.quote)
    value = key_for(observation.field, observation.value)
    if not value or not quote or quote not in normalize_text(source[observation.page - 1]):
        return False
    if observation.field in DATE_FIELDS:
        return value in {parse_date(item) for item in re.findall(DATE_PATTERN, quote)}
    if observation.field == "plate" and not CAR_PLATE_PATTERN.fullmatch(str(value)):
        return False
    if observation.field in {"plate", "policy_number"}:
        pattern = r"[\s-]*".join(map(re.escape, str(value)))
        return bool(re.search(rf"(?<!\w){pattern}(?!\w)", quote, re.IGNORECASE))
    return str(value) in quote.casefold()


def review(pages: dict[Document, tuple[str, ...]], extraction: Extraction) -> Review:
    grouped: dict[tuple[Document, Field], list[Observation]] = defaultdict(list)
    findings: list[Finding] = []
    seen: set[tuple] = set()
    for item in extraction.observations:
        signature = (item.field, item.document, item.page, item.value, item.quote)
        if signature in seen:
            continue
        seen.add(signature)
        if item.field not in REQUIRED[item.document] or not supports(item, pages):
            findings.append(Finding(
                "unverified_evidence",
                f"No se pudo verificar {FIELD_LABELS[item.field].lower()} en {DOCUMENT_LABELS[item.document].lower()}.",
            ))
            continue
        grouped[item.document, item.field].append(item)

    singles: dict[tuple[Document, Field], Observation] = {}
    for document, fields in REQUIRED.items():
        if document not in pages:
            findings.append(Finding(f"missing_{document}", f"Falta el documento: {DOCUMENT_LABELS[document]}."))
            continue
        for field in fields:
            candidates = grouped[document, field]
            if not candidates:
                findings.append(Finding(
                    f"missing_{document}_{field}",
                    f"Falta {FIELD_LABELS[field].lower()} verificable en {DOCUMENT_LABELS[document].lower()}.",
                ))
            elif len({key_for(field, item.value) for item in candidates}) > 1:
                findings.append(Finding(
                    f"ambiguous_{document}_{field}",
                    f"{FIELD_LABELS[field]} presenta valores distintos en {DOCUMENT_LABELS[document].lower()}.",
                    tuple(candidates),
                ))
            else:
                singles[document, field] = candidates[0]

    for field in ("plate", "policy_number"):
        report, policy = singles.get(("report", field)), singles.get(("policy", field))
        if report and policy and key_for(field, report.value) != key_for(field, policy.value):
            findings.append(Finding(
                f"{field}_mismatch",
                f"{FIELD_LABELS[field]} inconsistente entre parte y póliza.",
                (report, policy),
            ))

    incident = singles.get(("report", "incident_date"))
    start = singles.get(("policy", "coverage_start"))
    end = singles.get(("policy", "coverage_end"))
    if start and end:
        start_date, end_date = parse_date(start.value), parse_date(end.value)
        if start_date and end_date:
            if start_date > end_date:
                findings.append(Finding("invalid_period", "Las fechas de vigencia de la póliza están invertidas.", (start, end)))
            elif incident and (occurred := parse_date(incident.value)) and not start_date <= occurred <= end_date:
                findings.append(Finding(
                    "date_outside_period",
                    "La fecha del siniestro está fuera de las fechas de vigencia indicadas.",
                    (incident, start, end),
                ))

    return Review(tuple(item for items in grouped.values() for item in items), tuple(findings))
