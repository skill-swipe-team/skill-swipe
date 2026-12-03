# Synthetic masking dataset

`masking_examples.json` contains 24 fully synthetic resume/profile texts for
NFR-06 and SSK-29. It is separate from the NFR-07 quality dataset: this file
checks that PII never reaches an external LLM and that masking preserves the
professional part of the text.

All contacts use reserved `.test` domains, `000` phone blocks and the fictional
city `Тестоград`. Do not replace these with real resumes or real contacts.

Each object has this schema:

| Field | Meaning |
| --- | --- |
| `id` | Stable `synth-resume-NN` identifier |
| `source` | `resume`, `profile` or `project` |
| `text` | Original synthetic text with PII |
| `expected_masked_text` | Exact `mask_pii(text).text` expectation |
| `expected_skills` | Canonical skill names from `skills_v1.csv` |
| `pii` | Values that must not appear in an outbound payload or journal |
| `placeholders` | Placeholders expected in the masked text |

The dataset is consumed by `backend/tests/test_ml_synthetic_resumes.py`.
Changing a text or masking rule requires regenerating `expected_masked_text`
and reviewing the PII list; do not update only one side.

`importance_cases.json` and `importance_report.json` belong to SSK-30. The
cases compare required and optional wording; the report records three runs at
`temperature=0`, importance order and deltas. See the README section
“Importance and stability evaluation”.
