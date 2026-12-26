"""MongoDB connection manager, pooling, schema/index bootstrapping, and FastAPI DB dependency."""

from __future__ import annotations

import atexit
import os
import re
import socket
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Generator, Iterable, List, Optional
from urllib.parse import urlparse

from bson import json_util
import mongomock
from pymongo import MongoClient, timeout as pymongo_timeout
from pymongo.database import Database
from pymongo.errors import PyMongoError

from backend.app.core.config import get_settings
from backend.app.core.logging import logger


_JSON_OPTS = json_util.JSONOptions(tz_aware=True, tzinfo=timezone.utc)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, str):
        parsed = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_iso(dt: Any) -> Optional[str]:
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    if isinstance(dt, datetime):
        return ensure_utc(dt).isoformat()
    return str(dt)


def strip_mongo_id(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if doc is None:
        return None
    cleaned = dict(doc)
    cleaned.pop("_id", None)
    return cleaned


def strip_mongo_ids(docs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [strip_mongo_id(d) for d in docs if d is not None]


def sanitize_mongo_uri(uri: str) -> str:
    """Return URI with userinfo credentials masked for safe logging/health output."""
    try:
        parsed = urlparse(uri)
        if parsed.username or parsed.password:
            host_part = parsed.hostname or "localhost"
            if parsed.port:
                host_part = f"{host_part}:{parsed.port}"
            return f"{parsed.scheme}://***:***@{host_part}{parsed.path}"
        return uri
    except Exception:
        return "mongodb://***"


def _is_local_loopback_uri(uri: str) -> bool:
    if not uri.startswith("mongodb://"):
        return False
    try:
        parsed = urlparse(uri)
        host = (parsed.hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def _probe_tcp_reachable(uri: str, timeout_sec: float = 0.35) -> bool:
    try:
        parsed = urlparse(uri)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 27017
        with socket.create_connection((host, port), timeout=timeout_sec):
            return True
    except OSError:
        return False


def _safe_db_filename(db_name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", (db_name or "researchscholar_ai").strip())
    return cleaned or "researchscholar_ai"


class MongoDatabaseManager:
    """Thread-safe singleton managing PyMongo MongoClient pooling, health checks, and schema setup."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._persist_lock = threading.Lock()
        self._client: Optional[Any] = None
        self._uri: Optional[str] = None
        self._db_name: Optional[str] = None
        self._schema_initialized: bool = False
        self._override_db: Optional[Database] = None
        self._persist_path: Optional[Path] = None
        self._is_local_fallback: bool = False

    def set_override_database(self, db: Optional[Database]) -> None:
        with self._lock:
            self._override_db = db
            self._schema_initialized = False

    def reset(self) -> None:
        with self._lock:
            self._override_db = None
            self._schema_initialized = False
            self._persist_path = None
            self._is_local_fallback = False
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:
                    pass
                self._client = None
            self._uri = None
            self._db_name = None

    def _load_snapshot_into(self, client: mongomock.MongoClient, db_name: str, path: Path) -> None:
        if not path.exists():
            return
        try:
            raw = path.read_text(encoding="utf-8")
            if not raw.strip():
                return
            data = json_util.loads(raw, json_options=_JSON_OPTS)
            if not isinstance(data, dict):
                return
            db = client[db_name]
            for coll_name, docs in data.items():
                if isinstance(docs, list) and docs:
                    db[coll_name].insert_many(docs)
        except Exception as exc:
            logger.warning("Failed to load local MongoDB fallback snapshot (%s): %s", path, exc)

    def _save_snapshot_locked(self) -> None:
        if self._persist_path is None or self._client is None or self._override_db is not None or not self._db_name:
            return
        try:
            db = self._client[self._db_name]
            payload: Dict[str, List[Dict[str, Any]]] = {}
            for coll_name in sorted(db.list_collection_names()):
                if coll_name.startswith("system."):
                    continue
                payload[coll_name] = list(db[coll_name].find({}, {"_id": 0}))
            self._persist_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._persist_path.with_suffix(".json.tmp")
            tmp_path.write_text(json_util.dumps(payload, json_options=_JSON_OPTS), encoding="utf-8")
            os.replace(tmp_path, self._persist_path)
        except Exception as exc:
            logger.warning("Failed to persist local MongoDB fallback snapshot: %s", exc)

    def persist_if_needed(self, db: Optional[Database] = None) -> None:
        if self._override_db is not None or self._persist_path is None or not self._is_local_fallback:
            return
        if db is not None and not isinstance(getattr(db, "client", None), mongomock.MongoClient):
            return
        with self._persist_lock:
            self._save_snapshot_locked()

    def _ensure_client(self) -> tuple[Any, str]:
        settings = get_settings()
        uri = settings.resolved_mongodb_uri
        db_name = settings.resolved_mongodb_db_name

        with self._lock:
            if self._client is not None and self._uri == uri and self._db_name == db_name:
                return self._client, self._db_name

            if self._client is not None:
                try:
                    self._client.close()
                except Exception:
                    pass
                self._client = None
                self._schema_initialized = False
                self._persist_path = None
                self._is_local_fallback = False

            if uri.startswith("mongomock://"):
                self._client = mongomock.MongoClient(tz_aware=True)
            elif (
                settings.MONGODB_LOCAL_FALLBACK
                and _is_local_loopback_uri(uri)
                and not _probe_tcp_reachable(uri)
            ):
                client = mongomock.MongoClient(tz_aware=True)
                snap_path = settings.local_mongomock_path / f"{_safe_db_filename(db_name)}.json"
                self._load_snapshot_into(client, db_name, snap_path)
                self._client = client
                self._persist_path = snap_path
                self._is_local_fallback = True
                logger.info(
                    "Local MongoDB server not detected at %s; activated disk-persisted local store (%s).",
                    sanitize_mongo_uri(uri),
                    snap_path,
                )
            else:
                self._client = MongoClient(
                    uri,
                    maxPoolSize=settings.MONGODB_MAX_POOL_SIZE,
                    minPoolSize=settings.MONGODB_MIN_POOL_SIZE,
                    maxIdleTimeMS=settings.MONGODB_MAX_IDLE_TIME_MS,
                    serverSelectionTimeoutMS=settings.MONGODB_SERVER_SELECTION_TIMEOUT_MS,
                    connectTimeoutMS=settings.MONGODB_CONNECT_TIMEOUT_MS,
                    socketTimeoutMS=settings.MONGODB_SOCKET_TIMEOUT_MS,
                    retryWrites=True,
                    retryReads=True,
                    tz_aware=True,
                )
            self._uri = uri
            self._db_name = db_name
            return self._client, self._db_name

    def get_database(self, init_schema: bool = True) -> Database:
        with self._lock:
            if self._override_db is not None:
                return self._override_db
        client, db_name = self._ensure_client()
        db = client[db_name]
        if init_schema and not self._schema_initialized:
            self._try_init_schema(db)
        return db

    def is_mock(self, db: Optional[Database] = None) -> bool:
        target = db if db is not None else self.get_database(init_schema=False)
        return isinstance(target.client, mongomock.MongoClient)

    def _try_init_schema(self, db: Database) -> bool:
        with self._lock:
            if self._schema_initialized:
                return True
        try:
            ensure_schema_and_indexes(db)
            with self._lock:
                self._schema_initialized = True
            return True
        except PyMongoError as exc:
            logger.warning("Deferred MongoDB schema/index setup (server unreachable): %s", exc.__class__.__name__)
            return False

    def ensure_ready(self) -> bool:
        db = self.get_database(init_schema=False)
        if isinstance(db.client, mongomock.MongoClient):
            db.client.admin.command("ping")
        else:
            with pymongo_timeout(1.5):
                db.client.admin.command("ping")
        ok = self._try_init_schema(db)
        self.persist_if_needed(db)
        return ok

    def ping(self) -> Dict[str, Any]:
        settings = get_settings()
        db = self.get_database(init_schema=False)
        is_mock_client = isinstance(db.client, mongomock.MongoClient)
        try:
            if is_mock_client:
                res = db.client.admin.command("ping")
            else:
                with pymongo_timeout(1.5):
                    res = db.client.admin.command("ping")
            ok = bool(res.get("ok"))
            if ok and not self._schema_initialized:
                self._try_init_schema(db)
                self.persist_if_needed(db)
            display_uri = (
                f"local-persisted://{db.name}"
                if (is_mock_client and self._is_local_fallback)
                else sanitize_mongo_uri(settings.resolved_mongodb_uri)
            )
            return {
                "connected": ok,
                "status": "connected" if ok else "offline",
                "backend": "mongomock" if is_mock_client else "mongodb",
                "database": db.name,
                "uri": display_uri,
                "error": None,
            }
        except Exception as exc:
            return {
                "connected": False,
                "status": "offline",
                "backend": "mongodb",
                "database": settings.resolved_mongodb_db_name,
                "uri": sanitize_mongo_uri(settings.resolved_mongodb_uri),
                "error": f"MongoDB connection failed ({exc.__class__.__name__}). Ensure MongoDB Community Server is running.",
            }

    def close(self) -> None:
        self.persist_if_needed()
        self.reset()


_mongo_manager = MongoDatabaseManager()
atexit.register(_mongo_manager.persist_if_needed)


def get_mongo_manager() -> MongoDatabaseManager:
    return _mongo_manager


def ensure_schema_and_indexes(db: Database) -> None:
    """Idempotently create MongoDB collections, $jsonSchema validators, and indexes."""
    from backend.app.models import COLLECTION_DEFINITIONS

    is_mock = isinstance(db.client, mongomock.MongoClient)
    existing_collections = set(db.list_collection_names())

    for coll_name, spec in COLLECTION_DEFINITIONS.items():
        schema = spec.get("validator")
        if coll_name not in existing_collections:
            if is_mock or not schema:
                db.create_collection(coll_name)
            else:
                db.create_collection(
                    coll_name,
                    validator={"$jsonSchema": schema},
                    validationLevel="moderate",
                    validationAction="error",
                )
        elif not is_mock and schema:
            try:
                db.command(
                    {
                        "collMod": coll_name,
                        "validator": {"$jsonSchema": schema},
                        "validationLevel": "moderate",
                        "validationAction": "error",
                    }
                )
            except PyMongoError as exc:
                # Some managed MongoDB tiers restrict collMod; indexes still apply cleanly.
                logger.debug("Skipping collMod for %s: %s", coll_name, exc)

        coll = db[coll_name]
        for keys, kwargs in spec.get("indexes", []):
            coll.create_index(keys, **kwargs)


def get_db() -> Generator[Database, None, None]:
    """FastAPI dependency returning the active PyMongo Database handle."""
    db = _mongo_manager.get_database()
    try:
        yield db
    finally:
        _mongo_manager.persist_if_needed(db)
