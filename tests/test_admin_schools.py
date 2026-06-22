"""Tests for site admin school (client) management with proper error handling."""

import pytest
from httpx import AsyncClient

SCHOOL_URL = "/api/v1/admin/schools"


def _school_payload(**overrides) -> dict:
    base = {
        "name": "Greenfield Academy",
        "email": "admin@greenfield.edu",
        "phone": "+254700000000",
        "address": "123 Education Lane, Nairobi",
        "plan": "basic",
        "max_students": 500,
        "max_teachers": 30,
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_create_school_success(client: AsyncClient):
    resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "Greenfield Academy"
    assert body["status"] == "pending"
    assert body["plan"] == "basic"


@pytest.mark.asyncio
async def test_create_school_duplicate_email_returns_409(client: AsyncClient):
    await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    resp = await client.post(
        f"{SCHOOL_URL}/", json=_school_payload(name="Other School")
    )
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "DUPLICATE"


@pytest.mark.asyncio
async def test_create_school_invalid_body_returns_422(client: AsyncClient):
    resp = await client.post(f"{SCHOOL_URL}/", json={"name": ""})
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_get_school_not_found_returns_404(client: AsyncClient):
    resp = await client.get(f"{SCHOOL_URL}/9999")
    assert resp.status_code == 404
    assert resp.json()["error_code"] == "NOT_FOUND"


@pytest.mark.asyncio
async def test_list_schools_empty(client: AsyncClient):
    resp = await client.get(f"{SCHOOL_URL}/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["schools"] == []
    assert body["total"] == 0


@pytest.mark.asyncio
async def test_list_schools_with_filter(client: AsyncClient):
    await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    await client.post(
        f"{SCHOOL_URL}/",
        json=_school_payload(name="Sunrise School", email="info@sunrise.edu"),
    )

    resp = await client.get(f"{SCHOOL_URL}/", params={"search": "sunrise"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["schools"][0]["name"] == "Sunrise School"


@pytest.mark.asyncio
async def test_activate_school(client: AsyncClient):
    create_resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    school_id = create_resp.json()["id"]

    resp = await client.post(f"{SCHOOL_URL}/{school_id}/activate")
    assert resp.status_code == 200
    assert resp.json()["status"] == "active"


@pytest.mark.asyncio
async def test_activate_deactivated_school_returns_422(client: AsyncClient):
    create_resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    school_id = create_resp.json()["id"]

    # Activate then deactivate
    await client.post(f"{SCHOOL_URL}/{school_id}/activate")
    await client.patch(
        f"{SCHOOL_URL}/{school_id}", json={"status": "deactivated"}
    )

    # Try to re-activate a deactivated school
    resp = await client.post(f"{SCHOOL_URL}/{school_id}/activate")
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_suspend_active_school(client: AsyncClient):
    create_resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    school_id = create_resp.json()["id"]

    await client.post(f"{SCHOOL_URL}/{school_id}/activate")
    resp = await client.post(f"{SCHOOL_URL}/{school_id}/suspend")
    assert resp.status_code == 200
    assert resp.json()["status"] == "suspended"


@pytest.mark.asyncio
async def test_suspend_non_active_school_returns_422(client: AsyncClient):
    create_resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    school_id = create_resp.json()["id"]

    # School is still pending — can't suspend
    resp = await client.post(f"{SCHOOL_URL}/{school_id}/suspend")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_delete_active_school_returns_422(client: AsyncClient):
    create_resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    school_id = create_resp.json()["id"]
    await client.post(f"{SCHOOL_URL}/{school_id}/activate")

    resp = await client.delete(f"{SCHOOL_URL}/{school_id}")
    assert resp.status_code == 422
    assert "deactivate" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_delete_deactivated_school_succeeds(client: AsyncClient):
    create_resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    school_id = create_resp.json()["id"]

    # Activate then deactivate
    await client.post(f"{SCHOOL_URL}/{school_id}/activate")
    await client.patch(
        f"{SCHOOL_URL}/{school_id}", json={"status": "deactivated"}
    )

    resp = await client.delete(f"{SCHOOL_URL}/{school_id}")
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_update_school_not_found(client: AsyncClient):
    resp = await client.patch(f"{SCHOOL_URL}/9999", json={"name": "Ghost"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_invalid_status_transition_returns_422(client: AsyncClient):
    create_resp = await client.post(f"{SCHOOL_URL}/", json=_school_payload())
    school_id = create_resp.json()["id"]

    # pending -> suspended is not allowed
    resp = await client.patch(
        f"{SCHOOL_URL}/{school_id}", json={"status": "suspended"}
    )
    assert resp.status_code == 422
    assert resp.json()["error_code"] == "VALIDATION_ERROR"
