"""Focused regression tests for final development completion fixes."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app.api.helpers import raise_for_llm_error
from backend.app.rag.rag_service import get_rag_service
from backend.app.tests.conftest import register_user


def _minimal_output3(project_id: str) -> dict:
    gap = {
        "gap_id": "gap-001",
        "title": "Dataset shift sensitivity",
        "description": "Evaluation across multiple hospitals remains sparse.",
        "gap_type": "Empirical Evaluation Gap",
        "gap_category": "Evidence-Supported Gap",
        "evidence_strength": "strong",
        "evidence_strength_label": "Strong evidence",
        "affected_paper_ids": ["p-1"],
        "supporting_papers": [{"paper_id": "p-1", "title": "Hospital Shift Paper"}],
        "supporting_evidence": [
            {
                "paper_id": "p-1",
                "finding": "Calibration error increased",
                "page": 1,
                "section": "Abstract",
                "excerpt": "Calibration error increased under external hospital validation.",
                "evidence_status": "abstract_only",
                "verification_status": "verified",
            }
        ],
        "proposed_research_questions": ["How does domain adaptation stabilize ECE?"],
        "proposed_objectives": ["Evaluate domain adaptation across hospitals."],
    }
    return {
        "schema_version": "3.0.0",
        "project_id": project_id,
        "research_topic": "Clinical Domain Shift",
        "research_question": "What gaps exist under external shift?",
        "papers_analysed": [
            {
                "paper_id": "p-1",
                "title": "Hospital Shift Paper",
                "authors": ["J. Doe"],
                "year": 2024,
                "doi": "10.1000/shift.2024",
                "abstract": "Calibration error increased under external hospital validation.",
                "source": "OpenAlex",
            }
        ],
        "candidate_research_gaps": [gap],
        "identified_research_gaps": [gap],
        "cross_paper_tensions": [],
        "evidence_sufficiency": {
            "is_sufficient": True,
            "sufficiency_level": "adequate",
            "message": "Sufficient evidence.",
        },
    }


def test_delete_project_cleans_persisted_faiss_vectorstore(client: TestClient):
    auth = register_user(client, email="faiss-clean@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    proj_resp = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "FAISS Cleanup Project", "research_topic": "RAG Index Cleanup"},
    )
    assert proj_resp.status_code == 201
    pid = proj_resp.json()["id"]

    store = get_rag_service().store
    vecs = np.ones((1, 8), dtype=np.float32)
    store.upsert_chunks(
        project_id=pid,
        vectors=vecs,
        metadata_list=[
            {
                "chunk_id": f"{pid}-chunk-1",
                "paper_id": "p-1",
                "document_id": "p-1",
                "title": "Indexed Paper",
                "authors": ["A. Author"],
                "page": 1,
                "section": "Abstract",
                "text": "Sample indexed chunk.",
            }
        ],
    )
    assert store.get_stats(pid)["index_exists"] is True

    del_resp = client.delete(f"/api/projects/{pid}", headers=hdr)
    assert del_resp.status_code == 200
    assert store.get_stats(pid)["index_exists"] is False


def test_history_and_snapshot_reports_preserve_validation_state(client: TestClient):
    auth = register_user(client, email="snap-history@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Snapshot & History Project", "research_topic": "Clinical Domain Shift"},
    ).json()["id"]

    # Validate BEFORE generating report #1 so report #1's snapshot is itself approved
    val_resp = client.put(
        f"/api/projects/{pid}/validation",
        headers=hdr,
        json={
            "output3_fingerprint": "fp-snap-1",
            "reviewer_name": "Prof. Lin",
            "claim_verifications": {"claim-1": {"status": "supported", "notes": "Verified"}},
            "gap_reviews": {
                "gap-001": {
                    "relevance": 5,
                    "evidence_support": 5,
                    "clarity": 4,
                    "researchability": 4,
                    "novelty_potential": 4,
                }
            },
            "reviewer_notes": "Approved prior to report compilation.",
        },
    )
    assert val_resp.status_code == 200
    assert val_resp.json()["validation"]["overall_status"] == "approved"

    gen = client.post(
        f"/api/projects/{pid}/reports/generate",
        headers=hdr,
        json={"output3Payload": _minimal_output3(pid)},
    )
    assert gen.status_code == 201
    rid = gen.json()["report"]["id"]
    assert gen.json()["report"]["review_status"] == "approved"

    # Snapshot detail & export must preserve the approved generation-time validation state
    snap_detail = client.get(f"/api/reports/{rid}?snapshot=true", headers=hdr)
    assert snap_detail.status_code == 200
    snap_report = snap_detail.json()["report"]
    assert snap_report["review_status"] == "approved"
    assert snap_report["is_validated_export"] is True

    snap_md = client.get(f"/api/reports/{rid}/export?format=markdown&snapshot=true", headers=hdr)
    assert snap_md.status_code == 200
    assert "Prof. Lin" in snap_md.text
    assert "Human review has not yet been completed" not in snap_md.text

    snap_pdf = client.get(f"/api/reports/{rid}/export?format=pdf&snapshot=true", headers=hdr)
    assert snap_pdf.status_code == 200
    assert snap_pdf.content.startswith(b"%PDF")

    # /api/history reports live status even after subsequent validation updates
    rev_resp = client.put(
        f"/api/projects/{pid}/validation",
        headers=hdr,
        json={
            "output3_fingerprint": "fp-snap-1",
            "reviewer_name": "Prof. Lin",
            "claim_verifications": {"claim-1": {"status": "revision_requested"}},
            "gap_reviews": {},
            "reviewer_notes": "Requesting extra citation check.",
        },
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["validation"]["overall_status"] == "revisions_required"

    hist = client.get(f"/api/history?project_id={pid}", headers=hdr)
    assert hist.status_code == 200
    hist_reports = hist.json()["reports"]
    assert len(hist_reports) == 1
    assert hist_reports[0]["review_status"] == "revisions_required"
    assert hist_reports[0]["snapshot_review_status"] == "approved"


def test_raise_for_llm_error_masks_internal_exception_details():
    with pytest.raises(HTTPException) as exc_info:
        raise_for_llm_error(RuntimeError("sqlite internal secret path /var/private/db.sqlite failed"))
    assert exc_info.value.status_code == 500
    assert "/var/private/db.sqlite" not in str(exc_info.value.detail)
    assert "unexpected internal server error" in str(exc_info.value.detail).lower()


def test_pdf_download_uses_sanitized_filename_header(client: TestClient):
    auth = register_user(client, email="safe-header@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    pid = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Header Safety", "research_topic": "PDF Upload Security"},
    ).json()["id"]

    # Minimal valid single-page PDF using PyMuPDF if available, else minimal %PDF- binary
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Clinical calibration validation results across hospitals.")
    pdf_bytes = doc.tobytes()

    up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-header-1"},
        files={"file": ('weird"; filename="evil.pdf', pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    file_id = up.json()["file"]["id"]

    dl = client.get(f"/api/files/{file_id}/download", headers=hdr)
    assert dl.status_code == 200
    disp = dl.headers.get("content-disposition", "")
    assert 'evil.pdf' in disp
    assert disp.count('"') == 2
