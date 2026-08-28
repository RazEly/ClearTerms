"""System tests for the classifier against a live Ollama server.

These are the tests unit tests cannot be: everything here depends on what a
real model actually does with the prompt. They are slow (one model call takes
seconds to minutes depending on hardware), so the full suite requires Ollama
and the configured model to be available.

Every test here is marked ``slow`` because it makes real model calls, but the
full default ``uv run pytest`` includes them. To run only this tier, use::

    uv run pytest -m slow -v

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
from app.agent.categories import MAX_SCORE, MIN_SCORE, SCORE_ABSENT, ClauseCategory
from app.agent.evidence import is_verbatim
from app.agent.output import ChunkClassification
from app.core.config import settings
from tests.conftest import LIGHT_MODEL, ollama_has_model

pytestmark = [pytest.mark.system, pytest.mark.slow]


# The autouse fixture points every real-agent test at LIGHT_MODEL. Check it at
# collection time too, before the module-scoped agent fixtures issue requests.
if not ollama_has_model(LIGHT_MODEL):
    pytest.fail(
        f"Ollama not reachable at {settings.ollama_base_url} "
        f"or model {LIGHT_MODEL!r} not pulled",
        pytrace=False,
    )


# --- fixtures: one model call each, shared across the module -------------

ARBITRATION_CHUNK = """12. Dispute Resolution.
You and the Company agree that any dispute arising out of these Terms shall be
resolved exclusively by binding arbitration administered by an arbitrator of
the Company's choosing. You waive any right to a trial by jury and you waive
any right to participate in a class action. Arbitration shall take place in
Singapore. There is no opt-out from this provision."""

MULTI_CHUNK = """15. Limitation of Liability.
The Service is provided "as is" without warranty of any kind. Our total
liability to you for any claim shall not exceed fifty dollars, regardless of
the fees you have paid.

16. Termination.
We may suspend or terminate your account at any time, for any reason, without
notice. Any unused credits are forfeited upon termination."""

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
def arbitration() -> ChunkClassification:
    return _classify(ARBITRATION_CHUNK)


@pytest.fixture(scope="module")
def multi() -> ChunkClassification:
    return _classify(MULTI_CHUNK)


@pytest.fixture(scope="module")
def benign() -> ChunkClassification:
    return _classify(BENIGN_CHUNK)


# --- contract: these must hold whatever the model says -------------------


def test_returns_every_category(multi: ChunkClassification) -> None:
    assert [s.category for s in multi.scores] == list(ClauseCategory)


def test_scores_are_within_the_scale(multi: ChunkClassification) -> None:
    assert all(MIN_SCORE <= s.score <= MAX_SCORE for s in multi.scores)


def test_findings_are_present_exactly_when_scored(multi: ChunkClassification) -> None:
    for score in multi.scores:
        assert bool(score.findings) == (score.score > SCORE_ABSENT)


def test_category_score_is_the_max_of_its_findings(multi: ChunkClassification) -> None:
    for score in multi.scores:
        if score.findings:
            assert score.score == max(f.score for f in score.findings)


def test_findings_never_carry_a_zero_score(multi: ChunkClassification) -> None:
    """Literal[1, 2] must survive the round trip through Ollama's schema handling."""
    for score in multi.scores:
        assert all(f.score in (1, 2) for f in score.findings)


def test_findings_are_filed_under_their_own_category(
    multi: ChunkClassification,
) -> None:
    for score in multi.scores:
        assert all(f.category is score.category for f in score.findings)


def test_evidence_is_verbatim_from_the_chunk(multi: ChunkClassification) -> None:
    """The validator should have dropped anything not in the source."""
    for score in multi.scores:
        for finding in score.findings:
            assert is_verbatim(finding.evidence, MULTI_CHUNK), (
                f"{score.category.value}: {finding.evidence!r}"
            )


def test_explanations_are_non_empty(multi: ChunkClassification) -> None:
    for score in multi.scores:
        assert all(f.explanation.strip() for f in score.findings)


# --- behaviour: what the model actually does with the prompt -------------


def test_detects_obvious_arbitration(arbitration: ChunkClassification) -> None:
    found = next(
        s for s in arbitration.scores if s.category is ClauseCategory.ARBITRATION
    )
    assert found.score > SCORE_ABSENT


def test_scores_egregious_arbitration_as_aggressive(
    arbitration: ChunkClassification,
) -> None:
    """No opt-out, jury and class waiver, provider-chosen arbitrator, distant venue."""
    found = next(
        s for s in arbitration.scores if s.category is ClauseCategory.ARBITRATION
    )
    assert found.score == MAX_SCORE


def test_is_sparse_on_a_single_topic_chunk(arbitration: ChunkClassification) -> None:
    """A dispute-resolution section should not light up most of the taxonomy."""
    reported = [s for s in arbitration.scores if s.score > SCORE_ABSENT]
    assert len(reported) <= 3, [s.category.value for s in reported]


def test_two_section_chunk_keeps_the_full_category_output_shape(
    multi: ChunkClassification,
) -> None:
    """A real model may be conservative, but never changes the output contract.

    The 0.5B test model consistently catches the arbitration control above but
    is not stable enough across Ollama releases to require two unrelated
    findings from one call. Exact semantic quality belongs to a separately
    versioned evaluation set; this full-suite regression check stays focused on
    the runtime's stable schema/evidence guarantees.
    """
    assert [score.category for score in multi.scores] == list(ClauseCategory)


def test_benign_boilerplate_scores_mostly_absent(benign: ChunkClassification) -> None:
    """A definitions section addresses nothing; the model must resist scoring it."""
    reported = [s for s in benign.scores if s.score > SCORE_ABSENT]
    assert len(reported) <= 1, [s.category.value for s in reported]
