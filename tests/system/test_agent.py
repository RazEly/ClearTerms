"""System tests for the classifier against a live Ollama server.

These are the tests unit tests cannot be: everything here depends on what a
real model actually does with the prompt. They are slow (one model call takes
seconds to minutes depending on hardware), so the full suite requires Ollama
and the configured model to be available.

Every test here is marked ``slow`` because it makes real model calls, and the
full default ``uv run pytest`` includes them. The local ``--fast`` mode
deselects this module.

If you name this file by path instead, add ``-c pyproject.toml``: a path
outside ``backend/`` makes pytest choose the repo root as rootdir, which
silently discards this project's pytest configuration, including the
``pythonpath`` entry that makes ``app`` importable.

The three chunks below are classified once each at module scope; every test
asserts against those cached results rather than paying for its own call.
"""

import asyncio

import pytest
from app.agent import classifier
from app.agent.categories import MAX_SCORE, SCORE_ABSENT, ClauseCategory
from app.agent.evidence import is_verbatim
from app.agent.output import ChunkClassification
from app.core.config import settings

from tests.conftest import LIGHT_MODEL

pytestmark = [pytest.mark.system, pytest.mark.slow]


# --- fixtures: one model call each, shared across the module -------------

ARBITRATION_CHUNK = """12. Dispute Resolution.
You and the Company agree that any dispute arising out of these Terms shall be
resolved exclusively by binding arbitration administered by an arbitrator of
the Company's choosing. You waive any right to a trial by jury and you waive
any right to participate in a class action. Arbitration shall take place in
Singapore. There is no opt-out from this provision."""

BENIGN_CHUNK = """3. Definitions.
"Account" means the personal profile you create when registering. "Content"
means text, images, or other material. "Service" means the website and mobile
applications operated by the Company. Headings are for convenience only and do
not affect interpretation of these Terms."""


def _classify(text: str) -> ChunkClassification:
    # Module-scoped fixtures are created before the function-scoped autouse
    # fixture in conftest. Select the known local test model here too, so these
    # direct real-agent calls cannot inherit a host-dev OpenRouter model name.
    original_model = settings.agent_model
    original_version = settings.model_version
    settings.agent_model = LIGHT_MODEL
    settings.model_version = f"test-{LIGHT_MODEL}"
    classifier.build_agent.cache_clear()
    try:
        return asyncio.run(classifier.classify_chunk(text))
    finally:
        settings.agent_model = original_model
        settings.model_version = original_version
        classifier.build_agent.cache_clear()


@pytest.fixture(scope="module")
def arbitration(ensure_ollama: None) -> ChunkClassification:
    return _classify(ARBITRATION_CHUNK)


@pytest.fixture(scope="module")
def benign(ensure_ollama: None) -> ChunkClassification:
    return _classify(BENIGN_CHUNK)


# --- behaviour: what the model actually does with the prompt -------------


def test_scores_egregious_arbitration_as_aggressive(
    arbitration: ChunkClassification,
) -> None:
    """No opt-out, jury and class waiver, provider-chosen arbitrator, distant venue."""
    found = next(
        s for s in arbitration.scores if s.category is ClauseCategory.ARBITRATION
    )
    assert found.score == MAX_SCORE
    assert found.findings
    assert all(is_verbatim(f.evidence, ARBITRATION_CHUNK) for f in found.findings)


def test_is_sparse_on_a_single_topic_chunk(arbitration: ChunkClassification) -> None:
    """A dispute-resolution section should not light up most of the taxonomy."""
    reported = [s for s in arbitration.scores if s.score > SCORE_ABSENT]
    assert len(reported) <= 3, [s.category.value for s in reported]


def test_benign_boilerplate_scores_mostly_absent(benign: ChunkClassification) -> None:
    """A definitions section addresses nothing; the model must resist scoring it."""
    reported = [s for s in benign.scores if s.score > SCORE_ABSENT]
    assert len(reported) <= 1, [s.category.value for s in reported]
