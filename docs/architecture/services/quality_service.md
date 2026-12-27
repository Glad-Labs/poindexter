# Quality Service

**File:** `src/cofounder_agent/poindexter/modules/content/quality_service.py`
**Tested by:** `src/cofounder_agent/tests/unit/services/test_quality_service.py`
**Last reviewed:** 2026-12-26

## What it does

`UnifiedQualityService.evaluate()` gives a draft a quick score from text
patterns, with no model call. It rates seven things from 0 to 100 (clarity,
accuracy, completeness, relevance, SEO, readability, engagement), then takes
points off for leaked artifacts (photo credits, image prompts, raw HTML) and
for AI-sounding writing (stock openers, buzzwords, filler).

It is an early estimate, not the article's grade. The `quality_evaluation`
stage runs it before the QA checks, and `qa.aggregate` replaces the score with
the one the checks produce. The early score is used only when no check
reviewed the draft.

A model-based mode and a mixed mode existed on paper and never worked. They
were removed in stack#2796, and `PATTERN_BASED` is the only
`EvaluationMethod`.

## Public API

- `UnifiedQualityService(database_service=None, qa_agent=None, *, site_config)`.
  `site_config` is required.
- `await evaluate(content, context=None, method=PATTERN_BASED, store_result=True) -> QualityAssessment`.
  `context` may hold `topic`, `keywords`, `audience`, `target_length`,
  `task_id`, `content_id`.
- `detect_truncation(content)`, `flesch_kincaid_grade_level(text)`: static helpers.
- `get_statistics()`: counters for this instance.

`QualityAssessment` has `dimensions`, `overall_score`, `passing`, `feedback`,
`suggestions`, `word_count`, `flesch_kincaid_grade_level` and
`truncation_detected`.

`passing` means the score reached `qa_pass_threshold` **and** the draft is not
cut off mid-sentence.

## Settings

Defaults are in `services/quality_scorers.py::qa_cfg`.

| Setting                                 | Default    | Effect                                                        |
| --------------------------------------- | ---------- | ------------------------------------------------------------- |
| `qa_pass_threshold`                     | `70`       | Score needed to pass                                          |
| `qa_critical_floor`                     | `50`       | If clarity or relevance is lower, the total is capped at it   |
| `qa_artifact_penalty_per` / `_max`      | `5` / `20` | Points off per kind of leaked artifact, and the most in total |
| `qa_fk_target_min` / `qa_fk_target_max` | `8` / `12` | Reading-grade range; outside it only adds a suggestion        |
| `qa_llm_patterns_enabled`               | `true`     | Turns the AI-writing penalties on or off                      |

Each AI-writing pattern has its own `qa_llm_*` settings:

```bash
poindexter settings list --search qa_llm_
```

Readability is not part of the critical floor: a dense technical post is not a
bad one (stack#1238).

## Where the scores are stored

The stage does not pass a task id, so `evaluate()` stores nothing itself. Near
the end of the run, `capture_training_data` writes one `quality_evaluations`
row and one `orchestrator_training_data` row.

Rows from before 2026-12-26 hold **0 for all seven scores** (`overall_score` is
right): the stage passed them where the writer did not look. Their
`average_sentence_length` is also upside down. Nothing reads either table yet,
so no article was affected.

```sql
SELECT evaluation_timestamp, overall_score, clarity, relevance, passing
FROM quality_evaluations
ORDER BY evaluation_timestamp DESC LIMIT 20;
```

## Failure modes

- **The evaluator raises:** logged at ERROR, and it returns a low-scoring
  assessment with `passing=False`. The run continues.
- **The draft is cut off:** never passes, whatever it scored. The suggestion
  list says so first.
- **Storing the row fails:** logged, and the assessment is still returned.

## Try it

```python
import asyncio
from poindexter.modules.content.quality_service import UnifiedQualityService
from poindexter.services.site_config import SiteConfig

qs = UnifiedQualityService(site_config=SiteConfig())
result = asyncio.run(qs.evaluate("# Post\n\nBody...", context={"topic": "fastapi"}))
print(result.overall_score, result.passing, result.suggestions)
```

## See also

- [Multi-model QA](./multi_model_qa.md) and [QA gates](./qa_gates_db.md): the
  checks that decide whether an article ships.
- [Content validator](./content_validator.md): fixed rules, no score.
