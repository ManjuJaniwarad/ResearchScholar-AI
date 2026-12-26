"""Tests for MongoDB schema/indexes, credential masking, 503 PyMongoError handling, cascade delete, and SQLite->MongoDB migration."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import mongomock
import numpy as np
from fastapi.testclient import TestClient
from pymongo.errors import ConnectionFailure

from backend.app.core.database import get_mongo_manager, sanitize_mongo_uri
from backend.app.models import (
    ACTIVITY_LOGS_COLLECTION,
    AGENT_EXECUTIONS_COLLECTION,
    AGENT_MESSAGES_COLLECTION,
    COLLECTION_DEFINITIONS,
    DISCOVERED_PAPERS_COLLECTION,
    DOCUMENT_CHUNKS_COLLECTION,
    EVIDENCE_RECORDS_COLLECTION,
    GENERATED_REPORTS_COLLECTION,
    ORCHESTRATION_RUNS_COLLECTION,
    PAPER_ANALYSES_COLLECTION,
    PASSWORD_RESET_TOKENS_COLLECTION,
    REFRESH_SESSIONS_COLLECTION,
    RESEARCH_GAPS_COLLECTION,
    RESEARCH_PROJECTS_COLLECTION,
    UPLOADED_FILES_COLLECTION,
    USERS_COLLECTION,
    VALIDATION_DECISIONS_COLLECTION,
)
from backend.app.rag.rag_service import get_rag_service
from backend.app.tests.conftest import make_real_pdf_bytes, register_user
from backend.scripts.migrate_sqlite_to_mongodb import TABLE_MIGRATION_PLAN, migrate_sqlite_to_mongodb


def _create_populated_legacy_sqlite(db_path: Path, upload_dir: Path, vector_dir: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            institution TEXT,
            orcid TEXT,
            research_field TEXT,
            ieee_institutional_url TEXT,
            role TEXT NOT NULL,
            terms_accepted INTEGER NOT NULL,
            terms_accepted_at TEXT,
            is_active INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_login_at TEXT
        );
        CREATE TABLE refresh_sessions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            user_agent TEXT,
            ip_address TEXT,
            is_revoked INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE password_reset_tokens (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            used INTEGER NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE research_projects (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            research_topic TEXT NOT NULL,
            research_question TEXT,
            objectives_json TEXT NOT NULL,
            domain TEXT,
            keywords_json TEXT NOT NULL,
            year_min INTEGER NOT NULL,
            year_max INTEGER NOT NULL,
            paper_count_pref INTEGER NOT NULL,
            preferred_sources_json TEXT NOT NULL,
            inclusion_terms_json TEXT NOT NULL,
            exclusion_terms_json TEXT NOT NULL,
            current_stage TEXT NOT NULL,
            status TEXT NOT NULL,
            custom_instructions TEXT,
            discovery_metadata_json TEXT,
            output1_json TEXT,
            output2_json TEXT,
            output3_json TEXT,
            agent_execution_log_json TEXT NOT NULL,
            last_opened_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE activity_logs (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            project_id TEXT,
            action TEXT NOT NULL,
            stage TEXT,
            status TEXT NOT NULL,
            details TEXT,
            metadata_json TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE discovered_papers (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            paper_id TEXT NOT NULL,
            title TEXT NOT NULL,
            authors_json TEXT NOT NULL,
            year INTEGER,
            doi TEXT,
            abstract TEXT,
            source TEXT NOT NULL,
            verified_source_url TEXT,
            pdf_url TEXT,
            open_access_status TEXT NOT NULL,
            full_text_status TEXT NOT NULL,
            citation_count INTEGER NOT NULL,
            venue TEXT,
            keywords_json TEXT NOT NULL,
            relevance_score REAL NOT NULL,
            relevance_explanation TEXT,
            is_selected INTEGER NOT NULL,
            is_saved INTEGER NOT NULL,
            tags_json TEXT NOT NULL,
            notes TEXT,
            metadata_warnings_json TEXT NOT NULL,
            raw_record_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE uploaded_files (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            paper_id TEXT NOT NULL,
            original_filename TEXT NOT NULL,
            storage_backend TEXT NOT NULL,
            storage_key TEXT NOT NULL,
            content_type TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            extraction_status TEXT NOT NULL,
            is_scanned INTEGER NOT NULL,
            warning TEXT,
            page_count INTEGER NOT NULL,
            section_count INTEGER NOT NULL,
            sections_json TEXT NOT NULL,
            pages_json TEXT NOT NULL,
            extracted_text TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE paper_analyses (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            paper_id TEXT NOT NULL,
            uploaded_file_id TEXT,
            title TEXT NOT NULL,
            document_status TEXT NOT NULL,
            analysis_status TEXT NOT NULL,
            analysis_engine TEXT NOT NULL,
            analysis_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE research_gaps (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            gap_id TEXT NOT NULL,
            title TEXT NOT NULL,
            gap_category TEXT NOT NULL,
            is_speculative INTEGER NOT NULL,
            evidence_strength TEXT NOT NULL,
            gap_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE evidence_records (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            paper_id TEXT NOT NULL,
            gap_id TEXT,
            finding_type TEXT NOT NULL,
            page INTEGER,
            section TEXT,
            excerpt TEXT NOT NULL,
            evidence_status TEXT NOT NULL,
            verification_status TEXT NOT NULL,
            verification_notes TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE validation_decisions (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            output3_fingerprint TEXT NOT NULL,
            report_version_number INTEGER NOT NULL,
            claim_verifications_json TEXT NOT NULL,
            gap_reviews_json TEXT NOT NULL,
            rq_alignments_json TEXT NOT NULL,
            completeness_checklist_json TEXT NOT NULL,
            verification_agent_result_json TEXT,
            audit_trail_json TEXT NOT NULL,
            reviewer_notes TEXT,
            overall_status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE generated_reports (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            research_topic TEXT NOT NULL,
            report_version TEXT NOT NULL,
            output3_fingerprint TEXT,
            review_status TEXT NOT NULL,
            output3_json TEXT NOT NULL,
            document_model_json TEXT NOT NULL,
            markdown_content TEXT NOT NULL,
            exports_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE orchestration_runs (
            id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL UNIQUE,
            user_id TEXT NOT NULL,
            project_id TEXT,
            research_topic TEXT NOT NULL,
            execution_status TEXT NOT NULL,
            snapshot_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE document_chunks (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            paper_id TEXT NOT NULL,
            uploaded_file_id TEXT,
            chunk_id TEXT NOT NULL UNIQUE,
            document_id TEXT NOT NULL,
            title TEXT NOT NULL,
            authors_json TEXT NOT NULL,
            year INTEGER,
            doi TEXT,
            source TEXT NOT NULL,
            page INTEGER,
            section TEXT NOT NULL,
            chunk_index INTEGER NOT NULL,
            content_scope TEXT NOT NULL,
            original_document_ref TEXT,
            chunk_text TEXT NOT NULL,
            word_count INTEGER NOT NULL,
            embedding_model TEXT NOT NULL,
            embedding_dim INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE agent_messages (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            execution_id TEXT,
            sender_agent TEXT NOT NULL,
            recipient_agent TEXT NOT NULL,
            message_type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE agent_executions (
            id TEXT PRIMARY KEY,
            project_id TEXT,
            user_id TEXT NOT NULL,
            agent_name TEXT NOT NULL,
            stage TEXT NOT NULL,
            model_used TEXT NOT NULL,
            status TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            token_usage_json TEXT NOT NULL,
            task_plan_json TEXT NOT NULL,
            reasoning_trace_json TEXT NOT NULL,
            tools_used_json TEXT NOT NULL,
            warnings_json TEXT NOT NULL,
            notes TEXT NOT NULL,
            error_detail TEXT,
            created_at TEXT NOT NULL
        );
        """
    )

    ts = "2026-12-01 12:00:00"
    exp = "2026-12-15 12:00:00"
    cur.execute(
        "INSERT INTO users VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("u-1", "Dr. Ada", "ada@uni.edu", "hashed-pw", "ETH", "0000-0001", "AI", None, "scholar", 1, ts, 1, ts, ts, ts),
    )
    cur.execute(
        "INSERT INTO refresh_sessions VALUES (?,?,?,?,?,?,?,?)",
        ("rs-1", "u-1", "hash-rs-1", "pytest", "127.0.0.1", 0, exp, ts),
    )
    cur.execute(
        "INSERT INTO password_reset_tokens VALUES (?,?,?,?,?,?)",
        ("prt-1", "u-1", "hash-prt-1", 0, exp, ts),
    )
    cur.execute(
        "INSERT INTO research_projects VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "proj-1",
            "u-1",
            "Legacy Project",
            "Clinical Edge AI",
            "How does quantization behave?",
            json.dumps(["Assess SRAM limits"]),
            "Healthcare AI",
            json.dumps(["Quantization"]),
            2020,
            2026,
            10,
            json.dumps(["OpenAlex"]),
            json.dumps(["clinical"]),
            json.dumps(["animal"]),
            "report",
            "completed",
            "Keep grounded",
            json.dumps({"total": 1}),
            json.dumps({"schema_version": "1.0.0", "papers": []}),
            json.dumps({"schema_version": "2.0.0", "papers": []}),
            json.dumps({"schema_version": "3.0.0", "candidate_research_gaps": []}),
            json.dumps([{"agent": "Discovery"}]),
            ts,
            ts,
            ts,
        ),
    )
    cur.execute(
        "INSERT INTO activity_logs VALUES (?,?,?,?,?,?,?,?,?)",
        ("act-1", "u-1", "proj-1", "Created project", "setup", "success", "Details", json.dumps({"k": "v"}), ts),
    )
    cur.execute(
        "INSERT INTO discovered_papers VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "dp-1",
            "proj-1",
            "u-1",
            "paper-1",
            "Quantized Edge Transformers",
            json.dumps(["A. Author"]),
            2025,
            "10.1000/test",
            "Abstract text.",
            "OpenAlex",
            "https://doi.org/10.1000/test",
            None,
            "gold",
            "full_text",
            12,
            "JAMIA",
            json.dumps(["Edge"]),
            0.91,
            "Highly relevant",
            1,
            1,
            json.dumps(["fav"]),
            "Key study",
            json.dumps([]),
            json.dumps({"paper_id": "paper-1"}),
            ts,
            ts,
        ),
    )

    pdf_path = upload_dir / "u-1" / "proj-1" / "study.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_bytes = make_real_pdf_bytes(["Abstract\nQuantized Edge Transformers page 1."])
    pdf_path.write_bytes(pdf_bytes)
    cur.execute(
        "INSERT INTO uploaded_files VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "uf-1",
            "u-1",
            "proj-1",
            "paper-1",
            "study.pdf",
            "local",
            "u-1/proj-1/study.pdf",
            "application/pdf",
            len(pdf_bytes),
            hashlib.sha256(pdf_bytes).hexdigest(),
            "full_text",
            0,
            None,
            1,
            1,
            json.dumps([{"title": "Abstract", "page": 1}]),
            json.dumps([{"pageNumber": 1, "text": "Quantized Edge Transformers page 1."}]),
            "Quantized Edge Transformers page 1.",
            ts,
        ),
    )
    cur.execute(
        "INSERT INTO paper_analyses VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        ("pa-1", "proj-1", "u-1", "paper-1", "uf-1", "Quantized Edge Transformers", "full_text", "complete", "Ollama", json.dumps({"paper_id": "paper-1"}), ts, ts),
    )
    cur.execute(
        "INSERT INTO research_gaps VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("rg-1", "proj-1", "u-1", "gap-1", "SRAM Constraint Gap", "Evidence-Supported Gap", 0, "strong", json.dumps({"gap_id": "gap-1"}), ts),
    )
    cur.execute(
        "INSERT INTO evidence_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("ev-1", "proj-1", "u-1", "paper-1", "gap-1", "Limitations", 1, "Abstract", "Limited SRAM.", "verbatim_full_text", "verified", None, ts),
    )
    cur.execute(
        "INSERT INTO validation_decisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "vd-1",
            "proj-1",
            "u-1",
            "fp-legacy-1",
            1,
            json.dumps({"c1": {"status": "supported"}}),
            json.dumps({"gap-1": {"decision": "approved"}}),
            json.dumps({}),
            json.dumps({"__meta__": {"reviewer_name": "Dr. Ada", "edited_claims": {}, "removed_claim_ids": []}}),
            None,
            json.dumps([{"actor": "Dr. Ada", "action": "approved"}]),
            "Looks solid",
            "approved",
            ts,
            ts,
        ),
    )
    cur.execute(
        "INSERT INTO generated_reports VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "rep-1",
            "proj-1",
            "u-1",
            "Report 1",
            "Clinical Edge AI",
            "3.0.0",
            "fp-legacy-1",
            "approved",
            json.dumps({"schema_version": "3.0.0"}),
            json.dumps({"tableOfContents": []}),
            "# Report 1",
            json.dumps([]),
            ts,
            ts,
        ),
    )
    cur.execute(
        "INSERT INTO orchestration_runs VALUES (?,?,?,?,?,?,?,?,?)",
        ("or-1", "exec-1", "u-1", "proj-1", "Clinical Edge AI", "COMPLETED", json.dumps({"status": "COMPLETED"}), ts, ts),
    )

    proj_vec_dir = vector_dir / "proj-1"
    proj_vec_dir.mkdir(parents=True, exist_ok=True)
    (proj_vec_dir / "meta.json").write_text(json.dumps([{"chunk_id": "chunk-1", "paper_id": "paper-1"}]), encoding="utf-8")
    cur.execute(
        "INSERT INTO document_chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "dc-1",
            "proj-1",
            "u-1",
            "paper-1",
            "uf-1",
            "chunk-1",
            "paper-1",
            "Quantized Edge Transformers",
            json.dumps(["A. Author"]),
            2025,
            "10.1000/test",
            "OpenAlex",
            1,
            "Abstract",
            1,
            "full_text",
            "study.pdf",
            "Quantized Edge Transformers page 1.",
            5,
            "nomic-embed-text",
            768,
            ts,
        ),
    )
    cur.execute(
        "INSERT INTO agent_messages VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("am-1", "proj-1", "u-1", "exec-1", "Agent 1", "Agent 2", "handoff", json.dumps({"paper_id": "paper-1"}), "delivered", ts),
    )
    cur.execute(
        "INSERT INTO agent_executions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "ae-1",
            "proj-1",
            "u-1",
            "AcademicDiscoveryAgent",
            "discovery",
            "qwen2.5:7b-instruct",
            "completed",
            145,
            json.dumps({"total_tokens": 50}),
            json.dumps(["Expand query"]),
            json.dumps([]),
            json.dumps(["local_corpus_search"]),
            json.dumps([]),
            "Completed",
            None,
            ts,
        ),
    )
    conn.commit()
    conn.close()


def test_sqlite_to_mongodb_migration_all_16_tables_idempotent_and_non_destructive(tmp_path: Path):
    legacy_db = tmp_path / "legacy.db"
    upload_dir = tmp_path / "uploads"
    vector_dir = tmp_path / "vectorstore"
    _create_populated_legacy_sqlite(legacy_db, upload_dir, vector_dir)
    before_sha = hashlib.sha256(legacy_db.read_bytes()).hexdigest()

    # Dry-run first validates without mutating target DB
    dry = migrate_sqlite_to_mongodb(
        legacy_db,
        dry_run=True,
        upload_dir=upload_dir,
        vector_store_dir=vector_dir,
    )
    assert dry["success"] is True
    assert dry["dry_run"] is True
    assert dry["total_sqlite_rows"] == 16
    assert dry["sqlite_sha256"] == before_sha

    mock_client = mongomock.MongoClient(tz_aware=True)
    mongo_db = mock_client["migrated_rs"]

    # First real run
    rep1 = migrate_sqlite_to_mongodb(
        legacy_db,
        db=mongo_db,
        upload_dir=upload_dir,
        vector_store_dir=vector_dir,
    )
    assert rep1["success"] is True
    assert rep1["sqlite_preserved"] is True
    assert rep1["total_sqlite_rows"] == 16
    assert rep1["verification"]["verified"] is True
    assert rep1["verification"]["orphan_counts"] == {}
    assert rep1["verification"]["files_present_on_disk"] == 1
    assert rep1["verification"]["faiss_projects_checked"] == 1
    assert rep1["verification"]["faiss_chunks_matched"] == 1
    assert len(rep1["tables"]) == len(TABLE_MIGRATION_PLAN) == 16

    for _table, coll, _mapper, _nk in TABLE_MIGRATION_PLAN:
        assert mongo_db[coll].count_documents({}) == 1

    # Verify JSON fields, booleans, and UTC timestamps migrated cleanly
    proj_doc = mongo_db[RESEARCH_PROJECTS_COLLECTION].find_one({"id": "proj-1"}, {"_id": 0})
    assert proj_doc is not None
    assert proj_doc["objectives_json"] == ["Assess SRAM limits"]
    assert proj_doc["status"] == "completed"
    assert proj_doc["created_at"].tzinfo is not None

    # Idempotent second re-run must update cleanly with zero duplicates
    rep2 = migrate_sqlite_to_mongodb(
        legacy_db,
        db=mongo_db,
        upload_dir=upload_dir,
        vector_store_dir=vector_dir,
    )
    assert rep2["success"] is True
    for _table, coll, _mapper, _nk in TABLE_MIGRATION_PLAN:
        assert mongo_db[coll].count_documents({}) == 1
        assert rep2["tables"][_table]["inserted"] == 0
        assert rep2["tables"][_table]["updated"] == 1

    # Source SQLite DB, uploaded PDF, and FAISS meta.json remain completely untouched
    assert hashlib.sha256(legacy_db.read_bytes()).hexdigest() == before_sha
    assert (upload_dir / "u-1" / "proj-1" / "study.pdf").exists()
    assert (vector_dir / "proj-1" / "meta.json").exists()
    mock_client.close()


def test_collection_definitions_cover_all_16_collections_and_credentials_masked():
    expected_colls = {
        USERS_COLLECTION,
        REFRESH_SESSIONS_COLLECTION,
        PASSWORD_RESET_TOKENS_COLLECTION,
        RESEARCH_PROJECTS_COLLECTION,
        ACTIVITY_LOGS_COLLECTION,
        DISCOVERED_PAPERS_COLLECTION,
        UPLOADED_FILES_COLLECTION,
        PAPER_ANALYSES_COLLECTION,
        RESEARCH_GAPS_COLLECTION,
        EVIDENCE_RECORDS_COLLECTION,
        VALIDATION_DECISIONS_COLLECTION,
        GENERATED_REPORTS_COLLECTION,
        ORCHESTRATION_RUNS_COLLECTION,
        DOCUMENT_CHUNKS_COLLECTION,
        AGENT_MESSAGES_COLLECTION,
        AGENT_EXECUTIONS_COLLECTION,
    }
    assert set(COLLECTION_DEFINITIONS.keys()) == expected_colls
    for coll_name, spec in COLLECTION_DEFINITIONS.items():
        assert "$jsonSchema" not in spec["validator"]  # raw schema object wrapped cleanly in ensure_schema_and_indexes
        assert spec["validator"]["bsonType"] == "object"
        assert len(spec["indexes"]) >= 1, coll_name

    masked = sanitize_mongo_uri("mongodb+srv://admin:SuperSecretPass!@cluster0.example.mongodb.net/researchscholar_ai")
    assert "SuperSecretPass!" not in masked
    assert "admin" not in masked
    assert "***:***@cluster0.example.mongodb.net/researchscholar_ai" in masked


def test_project_delete_cascades_all_collections_preserves_orchestration_and_handles_pymongo_error(client: TestClient, monkeypatch):
    auth = register_user(client, email="cascade@uni.edu")
    hdr = {"Authorization": f"Bearer {auth['access_token']}"}
    uid = auth["user"]["id"]

    proj = client.post(
        "/api/projects",
        headers=hdr,
        json={"title": "Cascade Delete Verification", "research_topic": "Distributed Systems"},
    ).json()
    pid = proj["id"]

    # Upload PDF & populate FAISS index + MongoDB child records
    pdf_bytes = make_real_pdf_bytes(["Abstract\nDistributed consensus safety guarantees under partition."])
    up = client.post(
        "/api/files/upload",
        headers=hdr,
        data={"project_id": pid, "paper_id": "p-cas-1"},
        files={"file": ("consensus.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201

    store = get_rag_service().store
    store.upsert_chunks(
        project_id=pid,
        vectors=np.ones((1, 8), dtype=np.float32),
        metadata_list=[{"chunk_id": f"{pid}-c1", "paper_id": "p-cas-1", "document_id": "p-cas-1", "title": "Consensus", "page": 1, "section": "Abstract", "text": "Safety"}],
    )

    db = get_mongo_manager().get_database()
    db[DISCOVERED_PAPERS_COLLECTION].insert_one({"id": "dp-c1", "project_id": pid, "user_id": uid, "paper_id": "p-cas-1", "title": "Consensus", "is_selected": True, "is_saved": False})
    db[ORCHESTRATION_RUNS_COLLECTION].insert_one({"id": "or-c1", "execution_id": "exec-cas-1", "user_id": uid, "project_id": pid, "research_topic": "Distributed Systems", "execution_status": "COMPLETED"})
    db[AGENT_MESSAGES_COLLECTION].insert_one({"id": "am-c1", "project_id": pid, "user_id": uid, "sender_agent": "A1", "recipient_agent": "A2", "message_type": "handoff", "payload_json": {}, "status": "delivered"})

    del_resp = client.delete(f"/api/projects/{pid}", headers=hdr)
    assert del_resp.status_code == 200
    assert db[RESEARCH_PROJECTS_COLLECTION].count_documents({"id": pid}) == 0
    assert db[DISCOVERED_PAPERS_COLLECTION].count_documents({"project_id": pid}) == 0
    assert db[UPLOADED_FILES_COLLECTION].count_documents({"project_id": pid}) == 0
    assert db[AGENT_MESSAGES_COLLECTION].count_documents({"project_id": pid}) == 0
    assert store.get_stats(pid)["index_exists"] is False

    # Orchestration run preserved with project_id nulled out
    or_doc = db[ORCHESTRATION_RUNS_COLLECTION].find_one({"id": "or-c1"}, {"_id": 0})
    assert or_doc is not None and or_doc["project_id"] is None

    # Health endpoint reports active DB backend status
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["db_backend"] in ("mongomock", "mongodb")
    assert health.json()["mongodb_reachable"] is True

    # Global PyMongoError handler sanitizes DB outages into 503 DB_UNAVAILABLE
    def _raise_conn(*args, **kwargs):
        raise ConnectionFailure("mongodb://secretuser:secretpass@127.0.0.1:27017 timed out")

    class _BrokenCollection:
        def find_one(self, *args, **kwargs):
            return _raise_conn()

        def find(self, *args, **kwargs):
            return _raise_conn()

    class _BrokenDB:
        def __getitem__(self, _name: str):
            return _BrokenCollection()

    get_mongo_manager().set_override_database(_BrokenDB())
    outage = client.get("/api/projects", headers=hdr)
    assert outage.status_code == 503
    body = outage.json()
    assert body["detail"]["code"] == "DB_UNAVAILABLE"
    assert "secretpass" not in json.dumps(body)
    assert "secretuser" not in json.dumps(body)


def test_local_loopback_unreachable_falls_back_to_persisted_mongomock(tmp_path: Path, monkeypatch):
    from backend.app.core.config import get_settings
    from backend.app.core.database import MongoDatabaseManager

    fallback_dir = tmp_path / "mongomock_store"
    monkeypatch.setenv("DATABASE_URL", "mongodb://127.0.0.1:29999/fallback_persist_test")
    monkeypatch.setenv("MONGODB_URI", "mongodb://127.0.0.1:29999/fallback_persist_test")
    monkeypatch.setenv("MONGODB_DB_NAME", "fallback_persist_test")
    monkeypatch.setenv("MONGODB_LOCAL_FALLBACK", "true")
    monkeypatch.setenv("MONGODB_LOCAL_FALLBACK_DIR", str(fallback_dir))
    get_settings.cache_clear()

    mgr = MongoDatabaseManager()
    try:
        assert mgr.ensure_ready() is True
        info = mgr.ping()
        assert info["connected"] is True
        assert info["status"] == "connected"
        assert info["backend"] == "mongomock"
        assert info["uri"] == "local-persisted://fallback_persist_test"

        db = mgr.get_database()
        db[USERS_COLLECTION].insert_one(
            {
                "id": "u-persist-1",
                "full_name": "Dr. Persist",
                "email": "persist@uni.edu",
                "password_hash": "hash",
                "role": "scholar",
                "terms_accepted": True,
                "is_active": True,
            }
        )
        mgr.close()

        snap_file = fallback_dir / "fallback_persist_test.json"
        assert snap_file.exists()

        # Re-open a fresh manager and confirm persisted records survive restart
        mgr2 = MongoDatabaseManager()
        try:
            assert mgr2.ensure_ready() is True
            db2 = mgr2.get_database()
            loaded = db2[USERS_COLLECTION].find_one({"id": "u-persist-1"}, {"_id": 0})
            assert loaded is not None
            assert loaded["email"] == "persist@uni.edu"
        finally:
            mgr2.close()
    finally:
        mgr.reset()
        get_settings.cache_clear()

