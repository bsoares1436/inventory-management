"""
Tests for tasks and purchase order API endpoints.
"""
import pytest

from main import purchase_orders, user_tasks


@pytest.fixture(autouse=True)
def clear_state():
    """Tasks and purchase orders are module-level state, so reset between tests."""
    user_tasks.clear()
    purchase_orders.clear()
    yield
    user_tasks.clear()
    purchase_orders.clear()


@pytest.fixture
def task(client):
    """A task created through the API."""
    return client.post(
        "/api/tasks",
        json={"title": "Reorder filters", "priority": "high", "dueDate": "2026-08-25"}
    ).json()


@pytest.fixture
def backlog_item(client):
    """A backlog item with no purchase order against it."""
    return client.get("/api/backlog").json()[0]


class TestTaskEndpoints:
    """Test suite for task endpoints."""

    def test_get_tasks_starts_empty(self, client):
        """Test that tasks start empty for a fresh server run."""
        response = client.get("/api/tasks")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_task(self, client):
        """Test creating a task."""
        response = client.post(
            "/api/tasks",
            json={"title": "Approve Tokyo orders", "priority": "medium", "dueDate": "2026-09-01"}
        )
        assert response.status_code == 201

        data = response.json()
        assert data["title"] == "Approve Tokyo orders"
        assert data["priority"] == "medium"
        assert data["dueDate"] == "2026-09-01"
        assert data["status"] == "pending"
        assert isinstance(data["id"], int)

    def test_created_task_is_listed(self, client, task):
        """Test that a created task shows up in the list."""
        data = client.get("/api/tasks").json()
        assert len(data) == 1
        assert data[0]["id"] == task["id"]

    def test_create_task_rejects_blank_title(self, client):
        """Test that a whitespace-only title is rejected."""
        response = client.post(
            "/api/tasks",
            json={"title": "   ", "priority": "low", "dueDate": "2026-09-01"}
        )
        assert response.status_code == 400
        assert "title" in response.json()["detail"].lower()

    def test_task_ids_never_collide_with_client_mock_tasks(self, client, task):
        """Test that API task ids stay clear of the client's mock task ids (1-4)."""
        assert task["id"] > 1000

    def test_task_ids_are_not_reused_after_delete(self, client, task):
        """Test that deleting a task does not free its id for the next one."""
        client.delete(f"/api/tasks/{task['id']}")

        response = client.post(
            "/api/tasks",
            json={"title": "Another task", "priority": "low", "dueDate": "2026-09-02"}
        )
        assert response.json()["id"] != task["id"]

    def test_toggle_task(self, client, task):
        """Test toggling a task between pending and completed."""
        response = client.patch(f"/api/tasks/{task['id']}")
        assert response.status_code == 200
        assert response.json()["status"] == "completed"

        response = client.patch(f"/api/tasks/{task['id']}")
        assert response.json()["status"] == "pending"

    def test_delete_task(self, client, task):
        """Test deleting a task."""
        response = client.delete(f"/api/tasks/{task['id']}")
        assert response.status_code == 200
        assert client.get("/api/tasks").json() == []

    def test_toggle_nonexistent_task(self, client):
        """Test toggling a task that doesn't exist."""
        response = client.patch("/api/tasks/999999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_delete_nonexistent_task(self, client):
        """Test deleting a task that doesn't exist."""
        response = client.delete("/api/tasks/999999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()


class TestPurchaseOrderEndpoints:
    """Test suite for purchase order endpoints."""

    def test_create_purchase_order(self, client, backlog_item):
        """Test raising a purchase order against a backlog item."""
        response = client.post(
            "/api/purchase-orders",
            json={
                "backlog_item_id": backlog_item["id"],
                "supplier_name": "Acme Parts",
                "quantity": 350,
                "unit_cost": 12.5,
                "expected_delivery_date": "2026-09-15",
                "notes": "rush"
            }
        )
        assert response.status_code == 201

        data = response.json()
        assert data["backlog_item_id"] == backlog_item["id"]
        assert data["supplier_name"] == "Acme Parts"
        assert data["quantity"] == 350
        assert data["unit_cost"] == 12.5
        assert data["status"] == "Pending"
        assert "id" in data

    def test_get_purchase_order_by_backlog_item(self, client, backlog_item):
        """Test fetching the purchase order raised against a backlog item."""
        created = client.post(
            "/api/purchase-orders",
            json={
                "backlog_item_id": backlog_item["id"],
                "supplier_name": "Acme Parts",
                "quantity": 10,
                "unit_cost": 5.0,
                "expected_delivery_date": "2026-09-15"
            }
        ).json()

        response = client.get(f"/api/purchase-orders/{backlog_item['id']}")
        assert response.status_code == 200
        assert response.json()["id"] == created["id"]

    def test_backlog_reports_purchase_order(self, client, backlog_item):
        """Test that the backlog flags an item once a PO covers it."""
        assert backlog_item["has_purchase_order"] is False
        assert backlog_item["purchase_order_id"] is None

        created = client.post(
            "/api/purchase-orders",
            json={
                "backlog_item_id": backlog_item["id"],
                "supplier_name": "Acme Parts",
                "quantity": 10,
                "unit_cost": 5.0,
                "expected_delivery_date": "2026-09-15"
            }
        ).json()

        updated = next(
            item for item in client.get("/api/backlog").json()
            if item["id"] == backlog_item["id"]
        )
        assert updated["has_purchase_order"] is True
        assert updated["purchase_order_id"] == created["id"]

    def test_create_duplicate_purchase_order(self, client, backlog_item):
        """Test that a backlog item cannot be covered by two purchase orders."""
        order = {
            "backlog_item_id": backlog_item["id"],
            "supplier_name": "Acme Parts",
            "quantity": 10,
            "unit_cost": 5.0,
            "expected_delivery_date": "2026-09-15"
        }
        client.post("/api/purchase-orders", json=order)

        response = client.post("/api/purchase-orders", json=order)
        assert response.status_code == 400
        assert "already" in response.json()["detail"].lower()

    def test_create_purchase_order_rejects_bad_input(self, client, backlog_item):
        """Test that quantity, cost and supplier are validated."""
        base = {
            "backlog_item_id": backlog_item["id"],
            "supplier_name": "Acme Parts",
            "quantity": 10,
            "unit_cost": 5.0,
            "expected_delivery_date": "2026-09-15"
        }

        for field, value in [("quantity", 0), ("unit_cost", -1), ("supplier_name", "  ")]:
            response = client.post("/api/purchase-orders", json={**base, field: value})
            assert response.status_code == 400

    def test_create_purchase_order_for_nonexistent_backlog_item(self, client):
        """Test raising a purchase order against a backlog item that doesn't exist."""
        response = client.post(
            "/api/purchase-orders",
            json={
                "backlog_item_id": "nonexistent-999",
                "supplier_name": "Acme Parts",
                "quantity": 10,
                "unit_cost": 5.0,
                "expected_delivery_date": "2026-09-15"
            }
        )
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_get_nonexistent_purchase_order(self, client):
        """Test fetching a purchase order that doesn't exist."""
        response = client.get("/api/purchase-orders/nonexistent-999")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()
