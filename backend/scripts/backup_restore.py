"""Cross-platform MongoDB + File Storage + FAISS Vectorstore Backup & Restore utility.

Exports every application collection via bson.json_util (preserving UTC timestamps & binary types)
alongside .data/uploads/ and .data/vectorstore/ into a SHA-256 verified ZIP archive, and restores
safely back into MongoDB and local storage directories without requiring external mongodump/mongorestore CLIs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from bson import json_util
from pymongo.database import Database

from backend.app.core.config import get_settings
from backend.app.core.database import ensure_schema_and_indexes, get_mongo_manager
from backend.app.models import COLLECTION_DEFINITIONS

ALL_COLLECTIONS = list(COLLECTION_DEFINITIONS.keys())


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_backup_archive(
    *,
    db: Database,
    output_zip: Path,
    upload_dir: Optional[Path] = None,
    vector_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    settings = get_settings()
    uploads_path = Path(upload_dir or settings.upload_path).resolve()
    vectors_path = Path(vector_dir or settings.vector_store_path).resolve()
    out_path = Path(output_zip).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    collection_counts: Dict[str, int] = {}
    checksums: Dict[str, str] = {}

    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for coll_name in ALL_COLLECTIONS:
            docs = list(db[coll_name].find({}, {"_id": 0}))
            collection_counts[coll_name] = len(docs)
            raw_json = json_util.dumps(docs, indent=2).encode("utf-8")
            arcname = f"collections/{coll_name}.json"
            checksums[arcname] = _sha256_bytes(raw_json)
            zf.writestr(arcname, raw_json)

        for label, base_dir in (("uploads", uploads_path), ("vectorstore", vectors_path)):
            if not base_dir.exists():
                continue
            for file_path in sorted(base_dir.rglob("*")):
                if file_path.is_file():
                    rel = file_path.relative_to(base_dir).as_posix()
                    arcname = f"files/{label}/{rel}"
                    raw_file = file_path.read_bytes()
                    checksums[arcname] = _sha256_bytes(raw_file)
                    zf.writestr(arcname, raw_file)

        manifest = {
            "schema_version": "1.0.0",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "database_name": getattr(db, "name", settings.MONGODB_DB_NAME),
            "collection_counts": collection_counts,
            "file_count": sum(1 for k in checksums if k.startswith("files/")),
            "checksums": checksums,
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2).encode("utf-8"))

    return manifest


def restore_backup_archive(
    *,
    db: Database,
    archive_zip: Path,
    upload_dir: Optional[Path] = None,
    vector_dir: Optional[Path] = None,
    drop_existing: bool = False,
) -> Dict[str, Any]:
    settings = get_settings()
    uploads_path = Path(upload_dir or settings.upload_path).resolve()
    vectors_path = Path(vector_dir or settings.vector_store_path).resolve()
    zip_path = Path(archive_zip).resolve()

    if not zip_path.is_file():
        raise FileNotFoundError(f"Backup archive not found: {zip_path}")

    with zipfile.ZipFile(zip_path, "r") as zf:
        if "manifest.json" not in zf.namelist():
            raise ValueError("Invalid backup archive: missing manifest.json")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        checksums: Dict[str, str] = manifest.get("checksums") or {}

        for arcname, expected_sha in checksums.items():
            raw = zf.read(arcname)
            if _sha256_bytes(raw) != expected_sha:
                raise ValueError(f"Checksum mismatch for archive entry: {arcname}")

        ensure_schema_and_indexes(db)
        restored_counts: Dict[str, int] = {}

        for coll_name in ALL_COLLECTIONS:
            arcname = f"collections/{coll_name}.json"
            if arcname not in zf.namelist():
                continue
            docs: List[Dict[str, Any]] = json_util.loads(zf.read(arcname).decode("utf-8"))
            if drop_existing:
                db[coll_name].delete_many({})
            inserted = 0
            for d in docs:
                doc_id = d.get("id")
                if doc_id:
                    db[coll_name].replace_one({"id": doc_id}, d, upsert=True)
                else:
                    db[coll_name].insert_one(d)
                inserted += 1
            restored_counts[coll_name] = inserted

        if drop_existing:
            for dpath in (uploads_path, vectors_path):
                if dpath.exists():
                    shutil.rmtree(dpath, ignore_errors=True)
        uploads_path.mkdir(parents=True, exist_ok=True)
        vectors_path.mkdir(parents=True, exist_ok=True)

        restored_files = 0
        for arcname in zf.namelist():
            if arcname.startswith("files/uploads/"):
                rel = arcname[len("files/uploads/") :]
                dest = (uploads_path / rel).resolve()
                if uploads_path not in dest.parents and dest != uploads_path:
                    raise ValueError(f"Unsafe upload path in archive: {arcname}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(arcname))
                restored_files += 1
            elif arcname.startswith("files/vectorstore/"):
                rel = arcname[len("files/vectorstore/") :]
                dest = (vectors_path / rel).resolve()
                if vectors_path not in dest.parents and dest != vectors_path:
                    raise ValueError(f"Unsafe vectorstore path in archive: {arcname}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(arcname))
                restored_files += 1

    return {
        "database_name": getattr(db, "name", settings.MONGODB_DB_NAME),
        "restored_collections": restored_counts,
        "restored_files": restored_files,
        "drop_existing": drop_existing,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backup or restore ResearchScholar AI MongoDB collections, PDF uploads, and FAISS indexes."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    b_parser = sub.add_parser("backup", help="Create a verified ZIP backup archive")
    b_parser.add_argument(
        "--output",
        default=f".data/backups/researchscholar_backup_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.zip",
        help="Destination ZIP archive path",
    )

    r_parser = sub.add_parser("restore", help="Restore from a verified ZIP backup archive")
    r_parser.add_argument("--input", required=True, help="Source ZIP archive path")
    r_parser.add_argument(
        "--drop-existing",
        action="store_true",
        help="Replace existing collection records and files before restoring",
    )

    args = parser.parse_args(argv)
    mgr = get_mongo_manager()
    mgr.ensure_ready()

    try:
        db = mgr.get_database()
        if args.command == "backup":
            manifest = create_backup_archive(db=db, output_zip=Path(args.output))
            print(json.dumps({"status": "backup_completed", "output": str(Path(args.output).resolve()), "manifest": manifest}, indent=2))
            return 0
        res = restore_backup_archive(
            db=db,
            archive_zip=Path(args.input),
            drop_existing=bool(args.drop_existing),
        )
        print(json.dumps({"status": "restore_completed", **res}, indent=2))
        return 0
    finally:
        mgr.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
