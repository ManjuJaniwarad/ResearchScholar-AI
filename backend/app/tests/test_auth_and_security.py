"""Tests for authentication, JWT refresh/logout, password reset, rate limiting, and user ownership isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.core.config import get_settings
from backend.app.core.security import auth_rate_limiter
from backend.app.tests.conftest import make_real_pdf_bytes, register_user


def test_registration_login_refresh_logout_and_password_reset(client: TestClient):
    # Weak password rejected
    bad_pw = client.post(
        "/api/auth/register",
        json={
            "full_name": "Test User",
            "email": "weak@uni.edu",
            "password": "short",
            "confirm_password": "short",
            "terms_accepted": True,
        },
    )
    assert bad_pw.status_code in (400, 422)

    # Register valid user
    reg = register_user(client, email="alice@uni.edu")
    access = reg["access_token"]
    refresh = reg["refresh_token"]

    # Duplicate email blocked with 409
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Alice Clone",
            "email": "alice@uni.edu",
            "password": "ScholarPass2026!",
            "confirm_password": "ScholarPass2026!",
            "terms_accepted": True,
        },
    )
    assert dup.status_code == 409

    # Profile read + update
    me_resp = client.get("/api/users/me", headers={"Authorization": f"Bearer {access}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@uni.edu"

    patch_resp = client.patch(
        "/api/users/me",
        headers={"Authorization": f"Bearer {access}"},
        json={"institution": "ETH Zurich", "orcid": "0000-0002-1825-0097"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["institution"] == "ETH Zurich"

    # Refresh token rotates cleanly & invalidates previous refresh session
    ref_resp = client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert ref_resp.status_code == 200
    new_refresh = ref_resp.json()["refresh_token"]

    reuse_old = client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert reuse_old.status_code == 401

    # Logout revokes refresh session
    out_resp = client.post("/api/auth/logout", json={"refresh_token": new_refresh})
    assert out_resp.status_code == 200
    after_logout = client.post("/api/auth/refresh", json={"refresh_token": new_refresh})
    assert after_logout.status_code == 401

    # Forgot password -> reset password
    forgot = client.post("/api/auth/forgot-password", json={"email": "alice@uni.edu"})
    assert forgot.status_code == 200
    reset_token = forgot.json()["reset_token_preview"]
    assert reset_token

    reset = client.post(
        "/api/auth/reset-password",
        json={
            "token": reset_token,
            "new_password": "UpdatedScholar2026!",
            "confirm_password": "UpdatedScholar2026!",
        },
    )
    assert reset.status_code == 200

    # Old password fails, new password works
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alice@uni.edu", "password": "ScholarPass2026!"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/auth/login",
        json={"email": "alice@uni.edu", "password": "UpdatedScholar2026!"},
    )
    assert good_login.status_code == 200


def test_unauthenticated_blocked_and_cross_user_ownership_isolated(client: TestClient):
    # Protected endpoints fail with 401 without token
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/reports").status_code == 401

    alice = register_user(client, email="alice@lab.org", full_name="Alice")
    bob = register_user(client, email="bob@lab.org", full_name="Bob")

    alice_hdr = {"Authorization": f"Bearer {alice['access_token']}"}
    bob_hdr = {"Authorization": f"Bearer {bob['access_token']}"}

    # Alice creates project & uploads PDF
    proj_resp = client.post(
        "/api/projects",
        headers=alice_hdr,
        json={
            "title": "Federated Learning Privacy Study",
            "research_topic": "Federated Learning in Healthcare",
            "research_question": "What privacy-utility trade-offs remain open?",
        },
    )
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["id"]

    pdf_bytes = make_real_pdf_bytes(["Abstract\nThis clinical federated learning study evaluates differential privacy."])
    up_resp = client.post(
        "/api/files/upload",
        headers=alice_hdr,
        data={"project_id": proj_id, "paper_id": "paper-1"},
        files={"file": ("study.pdf", pdf_bytes, "application/pdf")},
    )
    assert up_resp.status_code == 201
    file_id = up_resp.json()["file"]["id"]

    # Bob cannot read, modify, delete Alice's project or download her file
    assert client.get(f"/api/projects/{proj_id}", headers=bob_hdr).status_code == 403
    assert client.patch(f"/api/projects/{proj_id}", headers=bob_hdr, json={"title": "Hijacked"}).status_code == 403
    assert client.delete(f"/api/projects/{proj_id}", headers=bob_hdr).status_code == 403
    assert client.get(f"/api/files/{file_id}/download", headers=bob_hdr).status_code == 403
    assert client.delete(f"/api/files/{file_id}", headers=bob_hdr).status_code == 403

    # Bob's dashboard & projects remain isolated
    bob_dash = client.get("/api/dashboard", headers=bob_hdr)
    assert bob_dash.status_code == 200
    assert bob_dash.json()["total_projects"] == 0


def test_auth_rate_limiter_enforces_429(client: TestClient, monkeypatch):
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX_ATTEMPTS", "3")
    get_settings.cache_clear()
    auth_rate_limiter.reset()

    for _ in range(3):
        r = client.post("/api/auth/login", json={"email": "nobody@uni.edu", "password": "wrong"})
        assert r.status_code == 401

    limited = client.post("/api/auth/login", json={"email": "nobody@uni.edu", "password": "wrong"})
    assert limited.status_code == 429
    get_settings.cache_clear()
    auth_rate_limiter.reset()
