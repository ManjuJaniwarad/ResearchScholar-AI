"""MongoDB document schemas, factories, validators, and indexes for users & auth sessions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from pymongo import ASCENDING

from backend.app.core.database import ensure_utc, utcnow

USERS_COLLECTION = "users"
REFRESH_SESSIONS_COLLECTION = "refresh_sessions"
PASSWORD_RESET_TOKENS_COLLECTION = "password_reset_tokens"


def _uuid() -> str:
    return str(uuid.uuid4())


def new_user_doc(
    *,
    full_name: str,
    email: str,
    password_hash: str,
    institution: Optional[str] = None,
    orcid: Optional[str] = None,
    research_field: Optional[str] = None,
    ieee_institutional_url: Optional[str] = None,
    role: str = "scholar",
    terms_accepted: bool = True,
    terms_accepted_at: Optional[datetime] = None,
    is_active: bool = True,
    last_login_at: Optional[datetime] = None,
    user_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
    updated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = utcnow()
    return {
        "id": user_id or _uuid(),
        "full_name": full_name,
        "email": email.strip().lower(),
        "password_hash": password_hash,
        "institution": institution,
        "orcid": orcid,
        "research_field": research_field,
        "ieee_institutional_url": ieee_institutional_url,
        "role": role or "scholar",
        "terms_accepted": bool(terms_accepted),
        "terms_accepted_at": ensure_utc(terms_accepted_at),
        "is_active": bool(is_active),
        "created_at": ensure_utc(created_at) or now,
        "updated_at": ensure_utc(updated_at) or now,
        "last_login_at": ensure_utc(last_login_at),
    }


def new_refresh_session_doc(
    *,
    user_id: str,
    token_hash: str,
    expires_at: datetime,
    user_agent: Optional[str] = None,
    ip_address: Optional[str] = None,
    is_revoked: bool = False,
    session_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": session_id or _uuid(),
        "user_id": user_id,
        "token_hash": token_hash,
        "user_agent": user_agent,
        "ip_address": ip_address,
        "is_revoked": bool(is_revoked),
        "expires_at": ensure_utc(expires_at),
        "created_at": ensure_utc(created_at) or utcnow(),
    }


def new_password_reset_token_doc(
    *,
    user_id: str,
    token_hash: str,
    expires_at: datetime,
    used: bool = False,
    token_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    return {
        "id": token_id or _uuid(),
        "user_id": user_id,
        "token_hash": token_hash,
        "used": bool(used),
        "expires_at": ensure_utc(expires_at),
        "created_at": ensure_utc(created_at) or utcnow(),
    }


USERS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "full_name", "email", "password_hash", "role", "terms_accepted", "is_active", "created_at", "updated_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "full_name": {"bsonType": "string"},
        "email": {"bsonType": "string"},
        "password_hash": {"bsonType": "string"},
        "institution": {"bsonType": ["string", "null"]},
        "orcid": {"bsonType": ["string", "null"]},
        "research_field": {"bsonType": ["string", "null"]},
        "ieee_institutional_url": {"bsonType": ["string", "null"]},
        "role": {"bsonType": "string"},
        "terms_accepted": {"bsonType": "bool"},
        "terms_accepted_at": {"bsonType": ["date", "null"]},
        "is_active": {"bsonType": "bool"},
        "created_at": {"bsonType": "date"},
        "updated_at": {"bsonType": "date"},
        "last_login_at": {"bsonType": ["date", "null"]},
    },
}

REFRESH_SESSIONS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "user_id", "token_hash", "is_revoked", "expires_at", "created_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "token_hash": {"bsonType": "string"},
        "user_agent": {"bsonType": ["string", "null"]},
        "ip_address": {"bsonType": ["string", "null"]},
        "is_revoked": {"bsonType": "bool"},
        "expires_at": {"bsonType": "date"},
        "created_at": {"bsonType": "date"},
    },
}

PASSWORD_RESET_TOKENS_SCHEMA: Dict[str, Any] = {
    "bsonType": "object",
    "required": ["id", "user_id", "token_hash", "used", "expires_at", "created_at"],
    "properties": {
        "id": {"bsonType": "string"},
        "user_id": {"bsonType": "string"},
        "token_hash": {"bsonType": "string"},
        "used": {"bsonType": "bool"},
        "expires_at": {"bsonType": "date"},
        "created_at": {"bsonType": "date"},
    },
}

USER_COLLECTION_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    USERS_COLLECTION: {
        "validator": USERS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_users_id"}),
            ([("email", ASCENDING)], {"unique": True, "name": "ux_users_email"}),
        ],
    },
    REFRESH_SESSIONS_COLLECTION: {
        "validator": REFRESH_SESSIONS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_refresh_sessions_id"}),
            ([("token_hash", ASCENDING)], {"unique": True, "name": "ux_refresh_sessions_token_hash"}),
            ([("user_id", ASCENDING), ("is_revoked", ASCENDING)], {"name": "ix_refresh_sessions_user_revoked"}),
        ],
    },
    PASSWORD_RESET_TOKENS_COLLECTION: {
        "validator": PASSWORD_RESET_TOKENS_SCHEMA,
        "indexes": [
            ([("id", ASCENDING)], {"unique": True, "name": "ux_password_reset_tokens_id"}),
            ([("token_hash", ASCENDING)], {"unique": True, "name": "ux_password_reset_tokens_token_hash"}),
            ([("user_id", ASCENDING), ("used", ASCENDING)], {"name": "ix_password_reset_tokens_user_used"}),
        ],
    },
}
