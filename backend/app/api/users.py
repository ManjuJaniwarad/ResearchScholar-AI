"""Authenticated User Profile & Settings routes."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database

from backend.app.api.helpers import log_activity
from backend.app.core.database import get_db, utcnow
from backend.app.core.security import (
    get_current_user,
    hash_password,
    validate_password_strength,
    verify_password,
)
from backend.app.models.user import REFRESH_SESSIONS_COLLECTION, USERS_COLLECTION
from backend.app.schemas.auth import (
    ChangePasswordRequest,
    UserProfileUpdateRequest,
    UserPublic,
)

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.get("/me", response_model=UserPublic)
def get_me(current_user: Dict[str, Any] = Depends(get_current_user)):
    return UserPublic.model_validate(current_user)


@router.patch("/me", response_model=UserPublic)
def update_me(
    payload: UserProfileUpdateRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    updates: Dict[str, Any] = {"updated_at": utcnow()}
    if payload.full_name is not None:
        updates["full_name"] = " ".join(payload.full_name.strip().split())
    if payload.institution is not None:
        updates["institution"] = payload.institution.strip() or None
    if payload.orcid is not None:
        updates["orcid"] = payload.orcid.strip() or None
    if payload.research_field is not None:
        updates["research_field"] = payload.research_field.strip() or None
    if payload.ieee_institutional_url is not None:
        updates["ieee_institutional_url"] = payload.ieee_institutional_url.strip() or None

    uid = str(current_user["id"])
    db[USERS_COLLECTION].update_one({"id": uid}, {"$set": updates})
    updated = db[USERS_COLLECTION].find_one({"id": uid}, {"_id": 0})
    log_activity(db, user_id=uid, action="Updated researcher profile", stage="profile")
    return UserPublic.model_validate(updated)


@router.post("/me/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: Database = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    if payload.new_password != payload.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password and confirmation do not match.",
        )
    ok, err = validate_password_strength(payload.new_password)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=err)

    uid = str(current_user["id"])
    now = utcnow()
    db[USERS_COLLECTION].update_one(
        {"id": uid},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": now}},
    )
    db[REFRESH_SESSIONS_COLLECTION].update_many(
        {"user_id": uid, "is_revoked": False},
        {"$set": {"is_revoked": True}},
    )
    log_activity(db, user_id=uid, action="Changed password", stage="profile")
    return {"success": True, "message": "Password updated cleanly."}
