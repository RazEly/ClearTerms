"""Unit tests for provider-aware analysis cache handling."""

import pytest
from app.agent import classifier
from app.core.config import settings
from app.db.repos import documents
from app.models import Analysis
from app.schemas.analysis import ClauseCategory, ClauseScore, Finding
from app.services.analysis import get_analysis_detail, run_analysis
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession


async def test_fallback_scores_use_the_fallback_cache_version(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = await documents.create(session, "fallback-hash", None, "terms")

    async def fallback_result(text: str) -> classifier.AnalysisRun:
        return classifier.AnalysisRun(
            [
                ClauseScore(
                    category=ClauseCategory.ARBITRATION,
                    score=2,
                    findings=[
                        Finding(
                            category=ClauseCategory.ARBITRATION,
                            evidence="binding arbitration",
                            score=2,
                            explanation="The clause requires arbitration.",
                        )
                    ],
                )
            ],
            settings.ollama_fallback_model_version,
        )

    monkeypatch.setattr(classifier, "analyze_with_fallback", fallback_result)

    analyses = await run_analysis(session, document)

    assert [
        (analysis.category, analysis.score, analysis.model_version)
        for analysis in analyses
    ] == [("arbitration", 2, settings.ollama_fallback_model_version)]
    assert [
        (finding.evidence, finding.score, finding.explanation)
        for finding in analyses[0].findings
    ] == [("binding arbitration", 2, "The clause requires arbitration.")]


async def test_detail_returns_fallback_rows_when_openrouter_has_no_result(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", SecretStr("test-key"))
    document = await documents.create(session, "fallback-detail-hash", None, "terms")
    session.add(
        Analysis(
            document_id=document.id,
            category=ClauseCategory.ARBITRATION.value,
            score=2,
            model_version=settings.ollama_fallback_model_version,
        )
    )
    await session.flush()

    _, analyses = await get_analysis_detail(session, user_id=1, document_id=document.id)

    assert [
        (analysis.category, analysis.score, analysis.model_version)
        for analysis in analyses
    ] == [("arbitration", 2, settings.ollama_fallback_model_version)]
