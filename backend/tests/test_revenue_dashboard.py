"""Live regression coverage for the revenue dashboard tenant boundary."""

import json
import os
import unittest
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
                "total_revenue": 2250.0,
                "currency": "USD",
                "reservations_count": 4,
            },
        )
        self.assertEqual(
            tenant_b,
            {
                "property_id": "prop-001",
                "total_revenue": 0.0,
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
                    f"revenue:{tenant_id}:{property_id}",
                    json.dumps({"total": "999.00", "count": 99}),
                )
                with self.assertRaises(HTTPError) as error:
                    self._request(
                        f"/api/v1/dashboard/summary?property_id={property_id}",
                        token,
                    )
                self.assertEqual(error.exception.code, 404)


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


class TenantResolutionRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_unmapped_user_does_not_default_to_tenant_a(self):
        tenant_id = await TenantResolver.resolve_tenant_id(
            user_id="user-unmapped",
            user_email="unmapped@example.com",
        )
        self.assertIsNone(tenant_id)


if __name__ == "__main__":
    unittest.main()
