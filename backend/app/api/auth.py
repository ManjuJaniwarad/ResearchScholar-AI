"""Authentication routes: Register, Login, Refresh, Logout, Forgot Password, Reset Password."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from backend.app.api.helpers import log_activity
from backend.app.core.config import get_settings
from backend.app.core.database import ensure_utc, get_db, utcnow
from backend.app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    rate_limit_auth,
    validate_password_strength,
    verify_password,
)
from backend.app.models.user import (
    PASSWORD_RESET_TOKENS_COLLECTION,
    REFRESH_SESSIONS_COLLECTION,
    USERS_COLLECTION,
    new_password_reset_token_doc,
    new_refresh_session_doc,
    new_user_doc,
)
from backend.app.schemas.auth import (
    AuthTokenResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    RefreshTokenRequest,
    ResetPasswordRequest,
    UserLoginRequest,
    UserPublic,
    UserRegisterRequest,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _issue_session_tokens(db: Database, user: Dict[str, Any], response: Response) -> AuthTokenResponse:
    settings = get_settings()
    raw_session_secret = generate_opaque_token(24)
    session_doc = new_refresh_session_doc(
        user_id=user["id"],
        token_hash=hash_token(raw_session_secret),
        expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db[REFRESH_SESSIONS_COLLECTION].insert_one(dict(session_doc))

    access_token = create_access_token(user_id=user["id"], email=user["email"])
    refresh_token = create_refresh_token(user_id=user["id"], session_id=session_doc["id"])

    is_prod = settings.ENVIRONMENT.lower() == "production"
    response.set_cookie(
        key="rs_access_token",
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )

    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserPublic.model_validate(user),
    )


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: UserRegisterRequest,
    response: Response,
    db: Database = Depends(get_db),
    _: None = Depends(rate_limit_auth),
):
    if not payload.terms_accepted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You must accept the terms of service to register.",
        )
    if payload.password != payload.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password and confirmation do not match.",
        )
    ok, pw_err = validate_password_strength(payload.password)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pw_err)

    normalized_email = str(payload.email).strip().lower()
    existing = db[USERS_COLLECTION].find_one({"email": normalized_email}, {"_id": 0, "id": 1})
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    now = utcnow()
    user_doc = new_user_doc(
        full_name=payload.full_name,
        email=normalized_email,
        password_hash=hash_password(payload.password),
        institution=payload.institution,
        research_field=payload.research_field,
        terms_accepted=True,
        terms_accepted_at=now,
        last_login_at=now,
    )
    try:
        db[USERS_COLLECTION].insert_one(dict(user_doc))
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    log_activity(db, user_id=user_doc["id"], action="Registered account", stage="auth", details=normalized_email)
    return _issue_session_tokens(db, user_doc, response)


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: UserLoginRequest,
    response: Response,
    db: Database = Depends(get_db),
    _: None = Depends(rate_limit_auth),
):
    normalized_email = str(payload.email).strip().lower()
    user = db[USERS_COLLECTION].find_one({"email": normalized_email}, {"_id": 0})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email address or password.",
        )
    if not user.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is inactive.",
        )

    now = utcnow()
    db[USERS_COLLECTION].update_one(
        {"id": user["id"]},
        {"$set": {"last_login_at": now, "updated_at": now}},
    )
    user["last_login_at"] = now
    user["updated_at"] = now
    log_activity(db, user_id=user["id"], action="Signed in", stage="auth")
    return _issue_session_tokens(db, user, response)


@router.post("/refresh", response_model=AuthTokenResponse)
def refresh_session(
    payload: RefreshTokenRequest,
    response: Response,
    db: Database = Depends(get_db),
):
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    user_id = decoded.get("sub")
    session_id = decoded.get("sid")
    if not user_id or not session_id or not isinstance(user_id, str) or not isinstance(session_id, str):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    session = db[REFRESH_SESSIONS_COLLECTION].find_one(
        {"id": str(session_id), "user_id": str(user_id)},
        {"_id": 0},
    )
    now = utcnow()
    if not session or session.get("is_revoked", False):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked.")

    exp = ensure_utc(session["expires_at"])
    if exp is None or exp <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session expired.")

    user = db[USERS_COLLECTION].find_one(
        {"id": str(user_id), "is_active": True},
        {"_id": 0},
    )
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")

    db[REFRESH_SESSIONS_COLLECTION].update_one(
        {"id": str(session_id)},
        {"$set": {"is_revoked": True}},
    )
    return _issue_session_tokens(db, user, response)


@router.post("/logout")
def logout(
    response: Response,
    payload: RefreshTokenRequest | None = None,
    db: Database = Depends(get_db),
):
    if payload and payload.refresh_token:
        try:
            decoded = decode_token(payload.refresh_token, expected_type="refresh")
            sid = decoded.get("sid")
            if sid and isinstance(sid, str):
                db[REFRESH_SESSIONS_COLLECTION].update_one(
                    {"id": str(sid)},
                    {"$set": {"is_revoked": True}},
                )
        except HTTPException:
            pass
    response.delete_cookie("rs_access_token")
    return {"success": True, "message": "Signed out cleanly."}


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Database = Depends(get_db),
    _: None = Depends(rate_limit_auth),
):
    settings = get_settings()
    normalized_email = str(payload.email).strip().lower()
    user = db[USERS_COLLECTION].find_one({"email": normalized_email}, {"_id": 0, "id": 1})
    preview_token = None
    if user:
        raw_token = generate_opaque_token(24)
        reset_doc = new_password_reset_token_doc(
            user_id=user["id"],
            token_hash=hash_token(raw_token),
            expires_at=utcnow() + timedelta(minutes=30),
        )
        db[PASSWORD_RESET_TOKENS_COLLECTION].insert_one(dict(reset_doc))
        log_activity(db, user_id=user["id"], action="Requested password reset", stage="auth")
        if settings.ENVIRONMENT.lower() != "production":
            preview_token = raw_token

    return ForgotPasswordResponse(
        success=True,
        message=(
            "If an account exists for that email address, a secure password reset token has been generated."
        ),
        reset_token_preview=preview_token,
        expires_in_minutes=30,
    )


@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    db: Database = Depends(get_db),
    _: None = Depends(rate_limit_auth),
):
    if payload.new_password != payload.confirm_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Passwords do not match.")
    ok, pw_err = validate_password_strength(payload.new_password)
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pw_err)

    token_digest = hash_token(str(payload.token).strip())
    record = db[PASSWORD_RESET_TOKENS_COLLECTION].find_one({"token_hash": token_digest}, {"_id": 0})
    now = utcnow()
    if not record or record.get("used", False):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or already used reset token.")

    exp = ensure_utc(record["expires_at"])
    if exp is None or exp <= now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password reset token has expired.")

    user = db[USERS_COLLECTION].find_one({"id": str(record["user_id"])}, {"_id": 0, "id": 1})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")

    db[USERS_COLLECTION].update_one(
        {"id": user["id"]},
        {"$set": {"password_hash": hash_password(payload.new_password), "updated_at": now}},
    )
    db[PASSWORD_RESET_TOKENS_COLLECTION].update_one(
        {"id": record["id"]},
        {"$set": {"used": True}},
    )
    db[REFRESH_SESSIONS_COLLECTION].update_many(
        {"user_id": user["id"], "is_revoked": False},
        {"$set": {"is_revoked": True}},
    )
    log_activity(db, user_id=user["id"], action="Completed password reset", stage="auth")
    return {"success": True, "message": "Password reset successfully. Please sign in with your new password."}
