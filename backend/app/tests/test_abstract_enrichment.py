from unittest.mock import AsyncMock, patch

import httpx
import pytest

from backend.app.services.academic_search_service import (
    _fetch_crossref_abstract_by_doi,
    _fetch_openalex_abstract_by_doi,
    enrich_missing_abstracts,
)


@pytest.mark.asyncio
async def test_openalex_abstract_is_accepted_for_matching_doi():
    doi = "10.1234/example"
    abstract = "This study evaluates computer vision methods for retail shelf monitoring and product recognition."

    response = httpx.Response(
        200,
        json={
            "doi": f"https://doi.org/{doi}",
            "abstract_inverted_index": {"placeholder": [0]},
        },
        request=httpx.Request("GET", "https://api.openalex.org/works"),
    )

    with patch(
        "backend.app.services.academic_search_service._http_get_with_retry",
        new=AsyncMock(return_value=response),
    ), patch(
        "backend.app.services.academic_search_service.reconstruct_openalex_abstract",
        return_value=abstract,
    ):
        result = await _fetch_openalex_abstract_by_doi(
            AsyncMock(),
            doi,
        )

    assert result == abstract


@pytest.mark.asyncio
async def test_openalex_doi_mismatch_is_rejected():
    response = httpx.Response(
        200,
        json={
            "doi": "https://doi.org/10.1234/different",
            "abstract_inverted_index": {"placeholder": [0]},
        },
        request=httpx.Request("GET", "https://api.openalex.org/works"),
    )

    with patch(
        "backend.app.services.academic_search_service._http_get_with_retry",
        new=AsyncMock(return_value=response),
    ), patch(
        "backend.app.services.academic_search_service.reconstruct_openalex_abstract",
        return_value="This abstract must not be accepted.",
    ):
        result = await _fetch_openalex_abstract_by_doi(
            AsyncMock(),
            "10.1234/example",
        )

    assert result is None


@pytest.mark.asyncio
async def test_openalex_is_used_when_crossref_has_no_abstract():
    doi = "10.1234/example"
    abstract = "This study evaluates computer vision methods for retail shelf monitoring and product recognition."

    paper = {
        "title": "Retail shelf monitoring",
        "doi": doi,
        "abstract": None,
        "source": "Crossref",
    }

    with patch(
        "backend.app.services.academic_search_service._fetch_crossref_abstract_by_doi",
        new=AsyncMock(return_value=None),
    ), patch(
        "backend.app.services.academic_search_service._fetch_openalex_abstract_by_doi",
        new=AsyncMock(return_value=abstract),
    ):
        result = await enrich_missing_abstracts([paper])

    assert result[0]["abstract"] == abstract
    assert result[0]["source"] == "Crossref"
    assert result[0]["abstract_enrichment_source"] == "OpenAlex DOI lookup"
    assert result[0]["abstract_enrichment_verified"] is True
    assert result[0]["content_availability"] == "abstract_only"


@pytest.mark.asyncio
async def test_crossref_abstract_is_accepted_for_matching_doi():
    doi = "10.1234/example"
    abstract = "This study evaluates computer vision methods for retail shelf monitoring and product recognition."

    response = httpx.Response(
        200,
        json={"message": {"DOI": doi, "abstract": f"<jats:p>{abstract}</jats:p>"}},
        request=httpx.Request("GET", "https://api.crossref.org/works"),
    )

    with patch(
        "backend.app.services.academic_search_service._http_get_with_retry",
        new=AsyncMock(return_value=response),
    ):
        result = await _fetch_crossref_abstract_by_doi(
            AsyncMock(),
            doi,
        )

    assert result == abstract


@pytest.mark.asyncio
async def test_crossref_doi_mismatch_is_rejected():
    response = httpx.Response(
        200,
        json={
            "message": {
                "DOI": "10.1234/different",
                "abstract": "This is a sufficiently long abstract that must not be accepted for another DOI.",
            }
        },
        request=httpx.Request("GET", "https://api.crossref.org/works"),
    )

    with patch(
        "backend.app.services.academic_search_service._http_get_with_retry",
        new=AsyncMock(return_value=response),
    ):
        result = await _fetch_crossref_abstract_by_doi(
            AsyncMock(),
            "10.1234/example",
        )

    assert result is None


@pytest.mark.asyncio
async def test_enrichment_updates_availability_and_preserves_source():
    doi = "10.1234/example"
    abstract = "This study evaluates computer vision methods for retail shelf monitoring and product recognition."
    paper = {
        "title": "Retail shelf monitoring",
        "doi": doi,
        "abstract": None,
        "source": "OpenAlex",
        "full_text_status": "restricted",
    }

    with patch(
        "backend.app.services.academic_search_service._fetch_crossref_abstract_by_doi",
        new=AsyncMock(return_value=abstract),
    ):
        result = await enrich_missing_abstracts([paper])

    assert result[0]["abstract"] == abstract
    assert result[0]["source"] == "OpenAlex"
    assert result[0]["abstract_enrichment_source"] == "Crossref DOI lookup"
    assert result[0]["abstract_enrichment_verified"] is True
    assert result[0]["content_availability"] == "abstract_only"


@pytest.mark.asyncio
async def test_failed_enrichment_leaves_paper_metadata_unchanged():
    paper = {
        "title": "Retail shelf monitoring",
        "doi": "10.1234/example",
        "abstract": None,
        "source": "Crossref",
        "content_availability": "metadata_only",
    }

    with patch(
        "backend.app.services.academic_search_service._fetch_crossref_abstract_by_doi",
        new=AsyncMock(return_value=None),
    ), patch(
        "backend.app.services.academic_search_service._fetch_openalex_abstract_by_doi",
        new=AsyncMock(return_value=None),
    ):
        result = await enrich_missing_abstracts([paper])

    assert result[0]["abstract"] is None
    assert result[0]["source"] == "Crossref"
    assert "abstract_enrichment_source" not in result[0]
