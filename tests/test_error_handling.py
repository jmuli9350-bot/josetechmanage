"""Tests verifying that errors are properly propagated and never swallowed."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_get_nonexistent_asset_returns_404(client: AsyncClient):
    """NotFoundError is propagated as a 404 with structured body."""
    resp = await client.get("/api/v1/assets/9999")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error_code"] == "NOT_FOUND"
    assert "9999" in body["detail"]


@pytest.mark.asyncio
async def test_create_asset_with_invalid_body_returns_422(client: AsyncClient):
    """Pydantic validation errors become 422 with our error format."""
    resp = await client.post("/api/v1/assets/", json={})
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert "errors" in body["context"]


@pytest.mark.asyncio
async def test_create_asset_success(client: AsyncClient):
    """Successful creation returns 201 with asset data."""
    payload = {
        "name": "Web Server 01",
        "category": "server",
        "serial_number": "SRV-001",
        "location": "Rack A3",
        "purchase_cost": 2500.00,
    }
    resp = await client.post("/api/v1/assets/", json=payload)
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "Web Server 01"
    assert body["status"] == "active"


@pytest.mark.asyncio
async def test_duplicate_serial_number_returns_409(client: AsyncClient):
    """DuplicateError is propagated as a 409."""
    payload = {
        "name": "Server A",
        "category": "server",
        "serial_number": "DUPE-001",
    }
    resp1 = await client.post("/api/v1/assets/", json=payload)
    assert resp1.status_code == 201

    payload["name"] = "Server B"
    resp2 = await client.post("/api/v1/assets/", json=payload)
    assert resp2.status_code == 409
    body = resp2.json()
    assert body["error_code"] == "DUPLICATE"


@pytest.mark.asyncio
async def test_delete_active_asset_returns_422(client: AsyncClient):
    """ValidationError when trying to delete an active asset."""
    payload = {
        "name": "Laptop 01",
        "category": "laptop",
        "serial_number": "LAP-001",
    }
    resp = await client.post("/api/v1/assets/", json=payload)
    asset_id = resp.json()["id"]

    resp = await client.delete(f"/api/v1/assets/{asset_id}")
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert "retire" in body["detail"].lower()


@pytest.mark.asyncio
async def test_invalid_status_transition_returns_422(client: AsyncClient):
    """ValidationError on invalid status transitions."""
    payload = {
        "name": "Switch 01",
        "category": "network",
        "serial_number": "NET-001",
    }
    resp = await client.post("/api/v1/assets/", json=payload)
    asset_id = resp.json()["id"]

    # Active -> Provisioning is not allowed
    resp = await client.patch(
        f"/api/v1/assets/{asset_id}", json={"status": "provisioning"}
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["error_code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    """Health endpoint returns 200 when DB is reachable."""
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_update_nonexistent_asset_returns_404(client: AsyncClient):
    """NotFoundError propagated on update of missing asset."""
    resp = await client.patch("/api/v1/assets/9999", json={"name": "Ghost"})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_nonexistent_asset_returns_404(client: AsyncClient):
    """NotFoundError propagated on delete of missing asset."""
    resp = await client.delete("/api/v1/assets/9999")
    assert resp.status_code == 404
