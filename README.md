# Claims Review Assistant

A portfolio project for reviewing synthetic motor insurance claims. The app collects document evidence and flags discrepancies for a human reviewer.

The sample reports and policies are fictional. They document the complete, missing-policy, and mismatched-plate scenarios. The expected findings are in `samples/cases.json`.

## Rebuild the sample PDFs

```shell
python -m pip install -r requirements-dev.txt
python scripts/generate_samples.py
```
