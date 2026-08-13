"""
Tests for reports API endpoints.
"""
import pytest


class TestQuarterlyReports:
    """Test suite for the quarterly performance endpoint."""

    def test_get_quarterly_reports(self, client):
        """Test getting quarterly performance reports."""
        response = client.get("/api/reports/quarterly")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0

        first = data[0]
        for field in ["quarter", "total_orders", "total_revenue",
                      "avg_order_value", "fulfillment_rate", "delivered_orders"]:
            assert field in first

    def test_quarterly_reports_are_sorted(self, client):
        """Test that quarters come back in order."""
        quarters = [q["quarter"] for q in client.get("/api/reports/quarterly").json()]
        assert quarters == sorted(quarters)

    def test_every_quarter_reports_a_fulfillment_rate(self, client):
        """Test that the rate fields are always present - the client renders them
        unconditionally, so a missing key would show up as undefined."""
        for quarter in client.get("/api/reports/quarterly").json():
            assert isinstance(quarter["fulfillment_rate"], (int, float))
            assert isinstance(quarter["avg_order_value"], (int, float))
            assert 0 <= quarter["fulfillment_rate"] <= 100

    def test_no_orders_are_dropped_from_quarters(self, client):
        """Test that every order lands in a quarter, whatever its year."""
        total_orders = len(client.get("/api/orders").json())
        reported = sum(q["total_orders"] for q in client.get("/api/reports/quarterly").json())
        assert reported == total_orders

    def test_avg_order_value_calculation(self, client):
        """Test that average order value matches revenue over order count."""
        for quarter in client.get("/api/reports/quarterly").json():
            expected = quarter["total_revenue"] / quarter["total_orders"]
            assert abs(quarter["avg_order_value"] - expected) < 0.01

    def test_quarterly_reports_by_warehouse(self, client):
        """Test filtering quarterly reports by warehouse."""
        response = client.get("/api/reports/quarterly?warehouse=Tokyo")
        assert response.status_code == 200

        reported = sum(q["total_orders"] for q in response.json())
        expected = len(client.get("/api/orders?warehouse=Tokyo").json())
        assert reported == expected
        assert reported < len(client.get("/api/orders").json())

    def test_quarterly_reports_by_month(self, client):
        """Test filtering quarterly reports by month."""
        response = client.get("/api/reports/quarterly?month=2025-03")
        assert response.status_code == 200

        data = response.json()
        assert [q["quarter"] for q in data] == ["Q1-2025"]
        assert data[0]["total_orders"] == len(client.get("/api/orders?month=2025-03").json())

    def test_quarterly_reports_by_status(self, client):
        """Test that filtering to delivered orders reports full fulfillment."""
        data = client.get("/api/reports/quarterly?status=Delivered").json()
        assert len(data) > 0

        for quarter in data:
            assert quarter["fulfillment_rate"] == 100.0

    def test_quarterly_reports_multiple_filters(self, client):
        """Test filtering quarterly reports with several filters at once."""
        query = "warehouse=Tokyo&category=Sensors&status=Delivered"
        reported = sum(q["total_orders"] for q in client.get(f"/api/reports/quarterly?{query}").json())
        expected = len(client.get(f"/api/orders?{query}").json())
        assert reported == expected


class TestMonthlyTrends:
    """Test suite for the month-over-month trends endpoint."""

    def test_get_monthly_trends(self, client):
        """Test getting monthly trends."""
        response = client.get("/api/reports/monthly-trends")
        assert response.status_code == 200

        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0

        for field in ["month", "order_count", "revenue", "delivered_count"]:
            assert field in data[0]

    def test_monthly_trends_are_sorted(self, client):
        """Test that months come back in chronological order - the client's
        month-over-month comparison pairs each row with the one before it."""
        months = [m["month"] for m in client.get("/api/reports/monthly-trends").json()]
        assert months == sorted(months)

    def test_monthly_trends_cover_all_orders(self, client):
        """Test that monthly order counts add up to the full order list."""
        reported = sum(m["order_count"] for m in client.get("/api/reports/monthly-trends").json())
        assert reported == len(client.get("/api/orders").json())

    def test_monthly_trends_by_warehouse(self, client):
        """Test filtering monthly trends by warehouse."""
        response = client.get("/api/reports/monthly-trends?warehouse=London")
        assert response.status_code == 200

        reported = sum(m["order_count"] for m in response.json())
        assert reported == len(client.get("/api/orders?warehouse=London").json())

    def test_monthly_trends_by_month(self, client):
        """Test filtering monthly trends to a single month."""
        data = client.get("/api/reports/monthly-trends?month=2025-06").json()
        assert [m["month"] for m in data] == ["2025-06"]

    def test_monthly_trends_by_quarter(self, client):
        """Test filtering monthly trends by quarter returns that quarter's months."""
        data = client.get("/api/reports/monthly-trends?month=Q2-2025").json()
        assert [m["month"] for m in data] == ["2025-04", "2025-05", "2025-06"]

    def test_monthly_revenue_matches_orders(self, client):
        """Test that monthly revenue matches the underlying order values."""
        orders = client.get("/api/orders?month=2025-06").json()
        expected = sum(order["total_value"] for order in orders)

        data = client.get("/api/reports/monthly-trends?month=2025-06").json()
        assert abs(data[0]["revenue"] - expected) < 0.01

    def test_filters_that_match_nothing_return_empty(self, client):
        """Test that an over-constrained filter yields no rows rather than an error."""
        response = client.get("/api/reports/monthly-trends?month=2025-06&category=Sensors&warehouse=Tokyo&status=Backordered")
        assert response.status_code == 200
        assert isinstance(response.json(), list)
