"""Live regression coverage for the revenue dashboard tenant boundary."""

import json
import os
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import AsyncMock, patch

import redis
from sqlalchemy import text

from app.core.database_pool import db_pool
from app.core.tenant_resolver import TenantResolver
from app.services import reservations


class RevenueDashboardRegressionTests(unittest.TestCase):
    base_url = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
    redis_url = os.getenv("REDIS_URL", "redis://redis:6379/0")

    @classmethod
    def setUpClass(cls):
        cls.redis_client = redis.Redis.from_url(cls.redis_url, decode_responses=True)
        cls.tenant_a_token = cls._login(
            "sunset@propertyflow.com",
            "client_a_2024",
        )
        cls.tenant_b_token = cls._login(
            "ocean@propertyflow.com",
            "client_b_2024",
        )

    @classmethod
    def tearDownClass(cls):
        cls.redis_client.delete(
            "revenue:prop-001",
            "revenue:tenant-a:prop-001",
            "revenue:tenant-b:prop-001",
            "revenue:tenant-b:prop-002",
            "revenue:tenant-a:prop-004",
            "revenue:v2:tenant-a:prop-001:all",
            "revenue:v2:tenant-a:prop-001:2024-02",
            "revenue:v2:tenant-a:prop-001:2024-03",
            "revenue:v2:tenant-b:prop-001:all",
            "revenue:v2:tenant-b:prop-001:2024-03",
            "revenue:v2:tenant-b:prop-002:all",
            "revenue:v2:tenant-a:prop-004:all",
        )
        cls.redis_client.close()

    @classmethod
    def _request(cls, path, token=None, payload=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        request = Request(
            f"{cls.base_url}{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            headers=headers,
            method="POST" if payload is not None else "GET",
        )
        with urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())

    @classmethod
    def _login(cls, email, password):
        status, body = cls._request(
            "/api/v1/auth/login",
            payload={"email": email, "password": password},
        )
        if status != 200:
            raise AssertionError(f"Login failed: {status} {body}")
        return body["access_token"]

    def test_revenue_summary_is_tenant_scoped_and_ignores_legacy_key(self):
        self.redis_client.delete(
            "revenue:prop-001",
            "revenue:tenant-a:prop-001",
            "revenue:tenant-b:prop-001",
            "revenue:v2:tenant-a:prop-001:all",
            "revenue:v2:tenant-b:prop-001:all",
        )
        self.redis_client.set(
            "revenue:prop-001",
            json.dumps({"total": "1.00", "count": 99}),
        )

        _, tenant_a = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001",
            self.tenant_a_token,
        )
        _, tenant_b = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001",
            self.tenant_b_token,
        )
        _, tenant_a_repeat = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001",
            self.tenant_a_token,
        )
        _, tenant_b_repeat = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001",
            self.tenant_b_token,
        )

        self.assertEqual(
            tenant_a,
            {
                "property_id": "prop-001",
                "total_revenue": "2250.00",
                "currency": "USD",
                "reservations_count": 4,
            },
        )
        self.assertEqual(
            tenant_b,
            {
                "property_id": "prop-001",
                "total_revenue": "0.00",
                "currency": "USD",
                "reservations_count": 0,
            },
        )
        self.assertEqual(tenant_a_repeat, tenant_a)
        self.assertEqual(tenant_b_repeat, tenant_b)

    def test_cross_tenant_property_requests_return_404(self):
        cases = (
            (self.tenant_b_token, "prop-002"),
            (self.tenant_a_token, "prop-004"),
        )

        for token, property_id in cases:
            with self.subTest(property_id=property_id):
                tenant_id = "tenant-b" if property_id == "prop-002" else "tenant-a"
                self.redis_client.set(
                    f"revenue:v2:{tenant_id}:{property_id}:all",
                    json.dumps({"total": "999.00", "count": 99}),
                )
                with self.assertRaises(HTTPError) as error:
                    self._request(
                        f"/api/v1/dashboard/summary?property_id={property_id}",
                        token,
                    )
                self.assertEqual(error.exception.code, 404)

    def test_monthly_revenue_uses_property_timezone_for_revenue_and_count(self):
        self.redis_client.delete(
            "revenue:v2:tenant-a:prop-001:2024-02",
            "revenue:v2:tenant-a:prop-001:2024-03",
            "revenue:v2:tenant-b:prop-001:2024-03",
        )

        _, tenant_a_march = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001&month=3&year=2024",
            self.tenant_a_token,
        )
        _, tenant_a_february = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001&month=2&year=2024",
            self.tenant_a_token,
        )
        _, tenant_b_march = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001&month=3&year=2024",
            self.tenant_b_token,
        )

        self.assertEqual(
            tenant_a_march,
            {
                "property_id": "prop-001",
                "total_revenue": "2250.00",
                "currency": "USD",
                "reservations_count": 4,
            },
        )
        self.assertEqual(
            tenant_a_february["total_revenue"],
            "0.00",
        )
        self.assertEqual(tenant_a_february["reservations_count"], 0)
        self.assertEqual(tenant_b_march["total_revenue"], "0.00")
        self.assertEqual(tenant_b_march["reservations_count"], 0)

    def test_cache_isolated_by_reporting_period(self):
        all_time_key = "revenue:v2:tenant-a:prop-001:all"
        march_key = "revenue:v2:tenant-a:prop-001:2024-03"
        self.redis_client.delete(all_time_key, march_key)

        self._request(
            "/api/v1/dashboard/summary?property_id=prop-001",
            self.tenant_a_token,
        )
        self.redis_client.set(
            all_time_key,
            json.dumps({
                "property_id": "prop-001",
                "tenant_id": "tenant-a",
                "total": "999.00",
                "currency": "USD",
                "count": 99,
            }),
        )

        _, march = self._request(
            "/api/v1/dashboard/summary?property_id=prop-001&month=3&year=2024",
            self.tenant_a_token,
        )
        self.assertEqual(march["total_revenue"], "2250.00")
        self.assertEqual(march["reservations_count"], 4)
        self.assertTrue(self.redis_client.exists(march_key))

    def test_invalid_or_incomplete_periods_return_422(self):
        for query in (
            "month=3",
            "year=2024",
            "month=0&year=2024",
            "month=13&year=2024",
            "month=3&year=0",
            "month=12&year=9999",
        ):
            with self.subTest(query=query), self.assertRaises(HTTPError) as error:
                self._request(
                    f"/api/v1/dashboard/summary?property_id=prop-001&{query}",
                    self.tenant_a_token,
                )
            self.assertEqual(error.exception.code, 422)


class DatabasePoolRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_connection_and_async_session_context(self):
        await db_pool.initialize()
        try:
            async with db_pool.get_session() as session:
                result = await session.execute(text("SELECT 1"))
                self.assertEqual(result.scalar_one(), 1)
        finally:
            await db_pool.close()


class RevenueFailureRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_failure_is_not_replaced_with_fake_revenue(self):
        with patch.object(reservations.db_pool, "session_factory", None), patch.object(
            reservations.db_pool,
            "initialize",
            AsyncMock(side_effect=RuntimeError("database unavailable")),
        ):
            with self.assertRaisesRegex(RuntimeError, "database unavailable"):
                await reservations.calculate_total_revenue("prop-001", "tenant-a")


class MonthlyReportingPrecisionTests(unittest.TestCase):
    def test_exact_fractional_cent_aggregation_and_half_up_rounding(self):
        total = sum(
            (Decimal("333.333"), Decimal("333.333"), Decimal("333.334")),
            Decimal("0"),
        )
        self.assertEqual(total, Decimal("1000.000"))
        self.assertEqual(reservations.round_revenue(total), Decimal("1000.00"))
        self.assertEqual(
            reservations.round_revenue(Decimal("10.005")),
            Decimal("10.01"),
        )

    def test_month_boundaries_cover_dst_and_december_january(self):
        march_start, march_end = reservations.monthly_utc_boundaries(
            2024,
            3,
            "Europe/Paris",
        )
        self.assertEqual(
            march_start,
            datetime(2024, 2, 29, 23, tzinfo=timezone.utc),
        )
        self.assertEqual(
            march_end,
            datetime(2024, 3, 31, 22, tzinfo=timezone.utc),
        )

        december_start, december_end = reservations.monthly_utc_boundaries(
            2024,
            12,
            "Europe/Paris",
        )
        january_start, _ = reservations.monthly_utc_boundaries(
            2025,
            1,
            "Europe/Paris",
        )
        self.assertEqual(december_end, january_start)
        self.assertEqual(
            december_start,
            datetime(2024, 11, 30, 23, tzinfo=timezone.utc),
        )

    def test_maximum_supported_december_has_a_safe_next_month_boundary(self):
        _, end = reservations.monthly_utc_boundaries(9998, 12, "Europe/Paris")
        self.assertLessEqual(end.year, 9999)

        with self.assertRaisesRegex(ValueError, "between 1 and 9998"):
            reservations.monthly_utc_boundaries(9999, 12, "Europe/Paris")


class TenantResolutionRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_unmapped_user_does_not_default_to_tenant_a(self):
        tenant_id = await TenantResolver.resolve_tenant_id(
            user_id="user-unmapped",
            user_email="unmapped@example.com",
        )
        self.assertIsNone(tenant_id)


if __name__ == "__main__":
    unittest.main()
