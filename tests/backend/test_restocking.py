"""
Tests for restocking API endpoints.
"""
from datetime import datetime

import pytest

from main import submitted_restock_orders


@pytest.fixture(autouse=True)
def clear_submitted_orders():
    """Submitted restock orders are module-level state, so reset between tests."""
    submitted_restock_orders.clear()
    yield
    submitted_restock_orders.clear()


@pytest.fixture
def forecast(client):
    """A single demand forecast to build restock orders from."""
    return client.get("/api/demand").json()[0]


class TestDemandForecastRestockingFields:
    """Test suite for the cost fields restocking depends on."""

    def test_demand_forecasts_include_cost_and_lead_time(self, client):
        """Test that every forecast carries the fields budget math needs."""
        response = client.get("/api/demand")
        assert response.status_code == 200

        data = response.json()
        assert len(data) > 0

        for item in data:
            assert "unit_cost" in item
            assert "lead_time_days" in item
            assert isinstance(item["unit_cost"], (int, float))
            assert isinstance(item["lead_time_days"], int)
            assert item["unit_cost"] > 0
            assert item["lead_time_days"] > 0


class TestRestockOrderEndpoints:
    """Test suite for restock order endpoints."""

    def test_get_restock_orders_empty(self, client):
        """Test that no restock orders exist before any are submitted."""
        response = client.get("/api/restock-orders")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 0

    def test_create_restock_order(self, client, forecast):
        """Test submitting a restock order."""
        response = client.post("/api/restock-orders", json={
            "budget": 100000,
            "items": [{"item_sku": forecast["item_sku"], "quantity": 10}]
        })
        assert response.status_code == 201

        order = response.json()
        assert "id" in order
        assert order["order_number"].startswith("RST-")
        assert order["status"] == "Submitted"
        assert order["budget"] == 100000
        assert len(order["items"]) == 1

        item = order["items"][0]
        assert item["item_sku"] == forecast["item_sku"]
        assert item["item_name"] == forecast["item_name"]
        assert item["quantity"] == 10

    def test_create_restock_order_prices_come_from_forecast(self, client, forecast):
        """Test that cost and lead time are taken from server data, not the request."""
        response = client.post("/api/restock-orders", json={
            "budget": 100000,
            "items": [
                {"item_sku": forecast["item_sku"], "quantity": 5, "unit_cost": 0.01}
            ]
        })
        assert response.status_code == 201

        item = response.json()["items"][0]
        assert item["unit_cost"] == forecast["unit_cost"]
        assert item["lead_time_days"] == forecast["lead_time_days"]

    def test_restock_order_total_calculation(self, client, forecast):
        """Test that line totals and order total are calculated correctly."""
        quantity = 7
        response = client.post("/api/restock-orders", json={
            "budget": 100000,
            "items": [{"item_sku": forecast["item_sku"], "quantity": quantity}]
        })
        order = response.json()

        expected_line = quantity * forecast["unit_cost"]
        assert abs(order["items"][0]["line_total"] - expected_line) < 0.01
        assert abs(order["total_value"] - expected_line) < 0.01

    def test_restock_order_lead_time_is_slowest_item(self, client):
        """Test that order lead time is the max across lines, not the sum."""
        forecasts = client.get("/api/demand").json()
        chosen = sorted(forecasts, key=lambda f: f["lead_time_days"])[:2]
        assert len(chosen) == 2

        response = client.post("/api/restock-orders", json={
            "budget": 1000000,
            "items": [{"item_sku": f["item_sku"], "quantity": 1} for f in chosen]
        })
        order = response.json()

        assert order["lead_time_days"] == max(f["lead_time_days"] for f in chosen)

    def test_restock_order_expected_delivery_matches_lead_time(self, client, forecast):
        """Test that expected delivery is submitted date plus lead time days."""
        response = client.post("/api/restock-orders", json={
            "budget": 100000,
            "items": [{"item_sku": forecast["item_sku"], "quantity": 1}]
        })
        order = response.json()

        submitted = datetime.fromisoformat(order["submitted_date"])
        delivery = datetime.fromisoformat(order["expected_delivery"])
        assert (delivery - submitted).days == order["lead_time_days"]

    def test_submitted_order_appears_in_list(self, client, forecast):
        """Test that a submitted order is returned by the list endpoint."""
        created = client.post("/api/restock-orders", json={
            "budget": 100000,
            "items": [{"item_sku": forecast["item_sku"], "quantity": 3}]
        }).json()

        response = client.get("/api/restock-orders")
        assert response.status_code == 200

        data = response.json()
        assert len(data) == 1
        assert data[0]["order_number"] == created["order_number"]

    def test_order_numbers_increment(self, client, forecast):
        """Test that each submitted order gets a distinct sequential number."""
        payload = {
            "budget": 100000,
            "items": [{"item_sku": forecast["item_sku"], "quantity": 1}]
        }
        first = client.post("/api/restock-orders", json=payload).json()
        second = client.post("/api/restock-orders", json=payload).json()

        year = datetime.now().year
        assert first["order_number"] == f"RST-{year}-0001"
        assert second["order_number"] == f"RST-{year}-0002"

    def test_create_restock_order_rejects_empty_items(self, client):
        """Test that an order with no items is rejected."""
        response = client.post("/api/restock-orders", json={"budget": 1000, "items": []})
        assert response.status_code == 400

        assert "at least one item" in response.json()["detail"].lower()

    def test_create_restock_order_rejects_unknown_sku(self, client):
        """Test that an unknown SKU is rejected."""
        response = client.post("/api/restock-orders", json={
            "budget": 1000,
            "items": [{"item_sku": "NOPE-999", "quantity": 1}]
        })
        assert response.status_code == 400

        assert "unknown sku" in response.json()["detail"].lower()

    def test_create_restock_order_rejects_zero_quantity(self, client, forecast):
        """Test that a non-positive quantity is rejected."""
        response = client.post("/api/restock-orders", json={
            "budget": 1000,
            "items": [{"item_sku": forecast["item_sku"], "quantity": 0}]
        })
        assert response.status_code == 400

        assert "greater than zero" in response.json()["detail"].lower()

    def test_create_restock_order_rejects_over_budget(self, client, forecast):
        """Test that an order costing more than the budget is rejected."""
        response = client.post("/api/restock-orders", json={
            "budget": forecast["unit_cost"],
            "items": [{"item_sku": forecast["item_sku"], "quantity": 100}]
        })
        assert response.status_code == 400

        assert "exceeds budget" in response.json()["detail"].lower()

    def test_rejected_order_is_not_stored(self, client):
        """Test that a rejected order does not land in the submitted list."""
        client.post("/api/restock-orders", json={
            "budget": 1000,
            "items": [{"item_sku": "NOPE-999", "quantity": 1}]
        })

        assert client.get("/api/restock-orders").json() == []
