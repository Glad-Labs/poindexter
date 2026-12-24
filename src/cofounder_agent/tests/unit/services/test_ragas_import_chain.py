"""The locked ragas and langchain-community must import together.

ragas 0.4.0-0.4.3 hard-imported ``langchain_community.chat_models.vertexai``,
which langchain-community 0.4.2 removed. The pair was locked together once and
the whole Ragas QA rail was gone from 2026-06-29 to 07-11, showing only as
"judge or embedding backend likely unreachable" skips (poindexter#839). A pin
on langchain-community held until ragas 0.4.4 made the import optional
(poindexter#840). This is what is left to guard: the pairing in the lock works.
"""

from __future__ import annotations

import importlib.util

import pytest

pytestmark = pytest.mark.unit


def test_ragas_evaluate_imports():
    if importlib.util.find_spec("ragas") is None:
        pytest.skip("ragas not installed (optional `qa` extra)")
    from ragas import evaluate  # noqa: F401
    from ragas.metrics import faithfulness  # noqa: F401
