"""Evaluate review rules offline, or extraction and review against the API."""

import argparse
from dataclasses import dataclass

from claims.extractors import MODEL, ExtractionError, extract_live
from claims.review import key_for, review, supports
from claims.schema import Extraction, Observation

REPORT = {
    "incident_date": ("Fecha del siniestro", "2026-09-18"),
    "policy_number": ("Número de póliza", "DEMO-410"),
    "plate": ("Patente", "AB 123 CD"),
    "incident_description": ("Descripción", "Roce al salir de un estacionamiento."),
}
POLICY = {
    "policy_number": ("Número de póliza", "DEMO-410"),
    "plate": ("Patente", "AB 123 CD"),
    "coverage_start": ("Inicio de vigencia", "2026-08-01"),
    "coverage_end": ("Fin de vigencia", "2027-01-31"),
}


@dataclass(frozen=True)
class Case:
    name: str
    expected: tuple[str, ...] = ()
    report_change: tuple[tuple[str, str | None], ...] = ()
    policy_change: tuple[tuple[str, str | None], ...] = ()
    policy_present: bool = True


CASES = (
    Case("complete"),
    Case("missing-policy", ("missing_policy",), policy_present=False),
    Case("conflicting-plate", ("plate_mismatch",), policy_change=(("plate", "AB 128 CD"),)),
    Case("conflicting-policy", ("policy_number_mismatch",), policy_change=(("policy_number", "DEMO-411"),)),
    Case("after-policy", ("date_outside_period",), report_change=(("incident_date", "2027-02-01"),)),
    Case("before-policy", ("date_outside_period",), report_change=(("incident_date", "2026-07-31"),)),
    Case("on-first-day", report_change=(("incident_date", "2026-08-01"),)),
    Case("on-last-day", report_change=(("incident_date", "2027-01-31"),)),
    Case("inverted-policy", ("invalid_period",), policy_change=(("coverage_start", "2027-02-03"),)),
    Case("old-plate-format", report_change=(("plate", "ABC 123"),), policy_change=(("plate", "ABC123"),)),
    Case("dash-plate-format", policy_change=(("plate", "ab-123-cd"),)),
    Case("local-date-format", report_change=(("incident_date", "18/09/2026"),)),
    Case("missing-incident-date", ("missing_report_incident_date",), report_change=(("incident_date", None),)),
    Case("missing-description", ("missing_report_incident_description",), report_change=(("incident_description", None),)),
    Case("missing-report-plate", ("missing_report_plate",), report_change=(("plate", None),)),
    Case("missing-policy-plate", ("missing_policy_plate",), policy_change=(("plate", None),)),
    Case("missing-policy-start", ("missing_policy_coverage_start",), policy_change=(("coverage_start", None),)),
    Case("missing-policy-end", ("missing_policy_coverage_end",), policy_change=(("coverage_end", None),)),
    Case("missing-report-number", ("missing_report_policy_number",), report_change=(("policy_number", None),)),
    Case("two-discrepancies", ("plate_mismatch", "policy_number_mismatch"),
         policy_change=(("plate", "AB 128 CD"), ("policy_number", "DEMO-411"))),
)


def build_case(case: Case):
    pages = {}
    observations = []
    for document, fields, changes in (
        ("report", REPORT, dict(case.report_change)),
        ("policy", POLICY, dict(case.policy_change)),
    ):
        if document == "policy" and not case.policy_present:
            continue
        sections = []
        # Alternate layouts and split some inputs across two pages.
        for i, (field, (label, default)) in enumerate(fields.items()):
            value = changes.get(field, default)
            if value is None:
                continue
            page = 1 + int(i > 1 and len(case.name) % 2 == 0)
            while len(sections) < page:
                sections.append([])
            separator = " — " if len(case.name) % 3 == 0 else ": "
            quote = f"{label}{separator}{value}"
            sections[page - 1].append(quote)
            observations.append(Observation(
                document=document, field=field, page=page, value=value, quote=quote,
            ))
        pages[document] = tuple("\n".join(lines) for lines in sections)
    return pages, Extraction(observations=observations)


def field_keys(extraction: Extraction):
    return {(item.document, item.field, key_for(item.field, item.value)) for item in extraction.observations}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Call OpenRouter for each of the 20 fictional cases")
    parser.add_argument("--case", choices=[case.name for case in CASES], help="Evaluate one scenario")
    args = parser.parse_args()
    cases = [case for case in CASES if args.case is None or case.name == args.case]
    completed = 0
    interrupted = False
    exact = matches = predicted = expected = supported = citations = 0
    for index, case in enumerate(cases, start=1):
        if args.live:
            print(f"[{index}/{len(cases)}] {case.name}", flush=True)
        pages, reference = build_case(case)
        try:
            extracted = extract_live(pages) if args.live else reference
        except ExtractionError as exc:
            print(f"Evaluation stopped at {case.name}: {exc}")
            interrupted = True
            break
        completed += 1
        findings = {item.code for item in review(pages, extracted).findings}
        if findings == set(case.expected):
            exact += 1
        else:
            print(f"{case.name}: expected {sorted(case.expected)}, found {sorted(findings)}")
        if args.live:
            reference_keys, actual_keys = field_keys(reference), field_keys(extracted)
            matches += len(actual_keys & reference_keys)
            predicted += len(actual_keys)
            expected += len(reference_keys)
            supported += sum(supports(item, pages) for item in extracted.observations)
            citations += len(extracted.observations)
    print(f"Finding sets matched: {exact}/{completed} completed ({len(cases)} selected)")
    if args.live:
        print(f"Model: {MODEL}")
        print(f"Field precision: {matches}/{predicted}")
        print(f"Field recall: {matches}/{expected}")
        print(f"Supported citations: {supported}/{citations}")
    else:
        print("Offline rule check using reference observations. No model calls.")
    return 2 if interrupted else int(exact != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
