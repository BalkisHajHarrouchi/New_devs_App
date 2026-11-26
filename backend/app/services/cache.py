
import json
import redis.asyncio as redis
from typing import Dict, Any
import os

CACHE_VERSION = "v2"

redis_client = redis.Redis.from_url(
    os.getenv("REDIS_URL", "redis://localhost:6379/0")
)


async def get_revenue_summary(
    property_id: str,
    tenant_id: str,
    month: int | None = None,
    year: int | None = None,
) -> Dict[str, Any]:
    """
    Fetch revenue summary with tenant-scoped caching.
    """

    if not tenant_id:
        raise ValueError("Tenant ID is required")

    from app.services.reservations import (
        calculate_monthly_revenue,
        calculate_total_revenue,
        validate_reporting_period,
    )

    validate_reporting_period(month, year)

    period = "all" if month is None else f"{year:04d}-{month:02d}"
    # Versioned keys never read legacy property-only cache entries.
    cache_key = f"revenue:{CACHE_VERSION}:{tenant_id}:{property_id}:{period}"

    cached = await redis_client.get(cache_key)

    if cached:
        return json.loads(cached)

    if month is None:
        result = await calculate_total_revenue(property_id, tenant_id)
    else:
        result = await calculate_monthly_revenue(
            property_id,
            month,
            year,
            tenant_id=tenant_id,
        )

    await redis_client.setex(
        cache_key,
        300,
        json.dumps(result)
    )

    return result
