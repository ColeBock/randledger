from unittest.mock import MagicMock, patch

import httpx


def auth_headers(client, email: str = "alice@example.com", password: str = "strongpass1") -> dict:
    reg = client.post("/auth/register", json={"email": email, "password": password})
    assert reg.status_code == 201
    login = client.post("/auth/login", data={"username": email, "password": password})
    assert login.status_code == 200
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_check(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "db": "connected"}


def test_unauthenticated_accounts_blocked(client):
    res = client.get("/accounts")
    assert res.status_code == 401


def test_transfer_rejects_insufficient_funds(client):
    headers = auth_headers(client)
    acc1 = client.post("/accounts", json={"currency": "ZAR"}, headers=headers).json()
    acc2 = client.post("/accounts", json={"currency": "ZAR"}, headers=headers).json()
    client.post(f"/accounts/{acc1['id']}/deposit", json={"amount": "100.00"}, headers=headers)

    res = client.post(
        "/transfers",
        json={
            "from_account_id": acc1["id"],
            "to_account_id": acc2["id"],
            "amount": "500.00",
        },
        headers={**headers, "Idempotency-Key": "overdraft-test"},
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "Insufficient funds"

    accounts = client.get("/accounts", headers=headers).json()
    assert accounts[0]["balance"] == "100.00"
    assert accounts[1]["balance"] == "0.00"


def test_transfer_idempotency_prevents_double_charge(client):
    headers = auth_headers(client)
    zar = client.post("/accounts", json={"currency": "ZAR"}, headers=headers).json()
    usd = client.post("/accounts", json={"currency": "USD"}, headers=headers).json()
    client.post(f"/accounts/{zar['id']}/deposit", json={"amount": "2000.00"}, headers=headers)

    mock_response = MagicMock()
    mock_response.json.return_value = {"rate": 0.055}
    mock_response.raise_for_status.return_value = None

    payload = {
        "from_account_id": zar["id"],
        "to_account_id": usd["id"],
        "amount": "1000.00",
        "reference": "Idempotency test",
    }

    with patch("app.services.fx.httpx.get", return_value=mock_response):
        first = client.post(
            "/transfers",
            json=payload,
            headers={**headers, "Idempotency-Key": "same-key-001"},
        )
        second = client.post(
            "/transfers",
            json=payload,
            headers={**headers, "Idempotency-Key": "same-key-001"},
        )

    assert first.status_code == 201
    assert first.json()["idempotent_replay"] is False
    assert first.json()["credited_amount"] == "55.00"

    assert second.status_code == 201
    assert second.json()["idempotent_replay"] is True

    accounts = client.get("/accounts", headers=headers).json()
    assert accounts[0]["balance"] == "1000.00"  # Debited once, not twice
    assert accounts[1]["balance"] == "55.00"


def test_fx_timeout_uses_static_fallback(client):
    headers = auth_headers(client)
    zar = client.post("/accounts", json={"currency": "ZAR"}, headers=headers).json()
    usd = client.post("/accounts", json={"currency": "USD"}, headers=headers).json()
    client.post(f"/accounts/{zar['id']}/deposit", json={"amount": "1000.00"}, headers=headers)

    with patch("app.services.fx.httpx.get", side_effect=httpx.ConnectTimeout("timeout")):
        res = client.post(
            "/transfers",
            json={
                "from_account_id": zar["id"],
                "to_account_id": usd["id"],
                "amount": "100.00",
            },
            headers={**headers, "Idempotency-Key": "fallback-test"},
        )

    assert res.status_code == 201
    assert res.json()["rate_source"] == "static_fallback"
    assert res.json()["credited_amount"] == "5.50"


def test_invoice_vat_calculation_and_pdf_stream(client):
    headers = auth_headers(client)
    zar = client.post("/accounts", json={"currency": "ZAR"}, headers=headers).json()

    inv = client.post(
        "/invoices",
        json={
            "account_id": zar["id"],
            "client_name": "Table Mountain Tech",
            "subtotal": "1000.00",
        },
        headers=headers,
    )
    assert inv.status_code == 201
    data = inv.json()
    assert data["vat_amount"] == "150.00"
    assert data["total"] == "1150.00"

    pdf_res = client.get(f"/invoices/{data['id']}/pdf", headers=headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF")