from backend.app.services.academic_search_service import filter_papers


def test_inclusion_terms_require_up_to_two_matches():
    papers = [
        {"title": "Retail shelf monitoring using computer vision"},
        {"title": "Retail inventory management"},
        {"title": "Medical image segmentation"},
    ]

    result = filter_papers(
        papers,
        inclusion_terms=["retail", "computer vision", "planogram compliance"],
    )

    assert [paper["title"] for paper in result] == [
        "Retail shelf monitoring using computer vision"
    ]


def test_single_inclusion_term_requires_one_match():
    papers = [
        {"title": "Computer vision for shelf monitoring"},
        {"title": "Medical image segmentation"},
    ]

    result = filter_papers(papers, inclusion_terms=["computer vision"])

    assert len(result) == 1
    assert result[0]["title"] == "Computer vision for shelf monitoring"


def test_exclusion_terms_still_reject_matching_papers():
    papers = [
        {"title": "Retail shelf monitoring using computer vision"},
        {"title": "Retail shelf monitoring medical imaging"},
    ]

    result = filter_papers(
        papers,
        inclusion_terms=["retail", "shelf monitoring"],
        exclusion_terms=["medical imaging"],
    )

    assert len(result) == 1
    assert "computer vision" in result[0]["title"]


def test_year_range_is_preserved():
    papers = [
        {"title": "Older retail study", "year": 2014},
        {"title": "Current retail study", "year": 2024},
        {"title": "Future retail study", "year": 2027},
    ]

    result = filter_papers(
        papers,
        year_range=[2015, 2026],
        inclusion_terms=["retail"],
    )

    assert [paper["year"] for paper in result] == [2024]


def test_missing_year_and_abstract_do_not_cause_errors():
    papers = [
        {"title": "Retail shelf monitoring"},
        {"title": "Computer vision for retail shelves", "abstract": None},
    ]

    result = filter_papers(
        papers,
        inclusion_terms=["retail", "computer vision"],
    )

    assert len(result) == 1
    assert result[0]['title'] == 'Computer vision for retail shelves'

