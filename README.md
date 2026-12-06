# Claims Review Assistant

A Spanish-language tool for reviewing synthetic motor insurance claims. It extracts structured facts from a claim report and a policy, validates evidence, and flags discrepancies for a human reviewer. The project was inspired by claims-adjusting work in Argentina.

## Run the demo

```shell
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m uvicorn claims.app:app
```

Open [the local demo](http://127.0.0.1:8000) and switch among the complete case, missing policy, and conflicting plates. Open a source link to inspect the corresponding PDF page. These three examples use checked-in extraction responses and run without an API key.

## Human review

Open **Patentes contradictorias** and choose **Registrar decisión**. You can confirm a source value, record a corrected value with a reason, or request documentation. The history preserves the original value and its PDF citation alongside the reviewed value. The original rule finding stays visible with the latest review status. Use **Descargar revisión (PDF)** for a printable summary, citations, open items, and the decision history from this browser. Downloading a report requires no API key.

This workflow runs on the three synthetic examples. SQLite saves the history for each browser in `output/reviews.sqlite3`. Set `CLAIMS_REVIEW_DB` to use a different path. The demo uses a browser cookie to keep separate histories and to reopen your decisions. Upload analysis remains stateless.

## Architecture

1. **pypdf** reads the PDFs and keeps the original page numbers.
2. **Particle-1 (free)**, through OpenRouter Chat Completions with a strict JSON schema, proposes observations with verbatim evidence. **Pydantic** validates their shape.
3. **Python** checks whether evidence appears on the cited page, normalizes dates and identifiers, and flags missing fields, conflicting values, and dates outside the recorded policy period.
4. **FastAPI and Jinja2** render the review and its sources.

A correct citation proves that the text appears on the referenced page. Dates and identifiers also receive a value check. A human can follow the original evidence and decide coverage.

## Analyze your own synthetic documents

Set `CLAIMS_ENABLE_UPLOADS=1` and `OPENROUTER_API_KEY` in the server environment, then restart it. Keep the API key in your environment or deployment secret store. The backend sends the extracted text to OpenRouter, so use fictional documents. Uploads are disabled by default. Supported documents are PDFs with selectable text, up to 5 MB and 12 pages per document.

The first version covers one automotive review workflow and common Argentine car plates. The content of a real policy may require additional checks and context that are outside this prototype.

## Development

```shell
python scripts/generate_samples.py
python -m pytest -q
```

To run with Docker:

```shell
docker build -t claims-review-assistant .
docker run --rm -p 8000:8000 -v claims-review-data:/app/output claims-review-assistant
```

## Evaluation

The 20-case check covers missing documents and fields, inconsistent identifiers, date boundaries, and format variation across one- and two-page text inputs. The offline run uses reference observations, so its 20/20 result measures the review rules.

```shell
python -m scripts.evaluate
# Optional, performs one free-tier API request per case
python -m scripts.evaluate --live
# Optional, retry a single case
python -m scripts.evaluate --live --case two-discrepancies
```

The live run reports precision and recall for normalized fields, evidence support, and the number of exact finding sets.

On December 6, 2026, Particle 1 matched 18 of 19 completed synthetic finding sets. In the missing-policy case, the evidence check rejected an observation for the policy number in the claim report. OpenRouter returned HTTP 429 for the twentieth scenario, so the full live run was incomplete. Free-tier requests are subject to provider availability and rate limits. The application requests the free variant explicitly and has no paid fallback.

![Review showing conflicting plates and citations to both source documents](docs/claim-review.png)
