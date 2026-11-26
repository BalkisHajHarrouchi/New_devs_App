
import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database_pool import db_pool

logger = logging.getLogger(__name__)


async def calculate_monthly_revenue(
    property_id: str,
    month: int,
    year: int,
    db_session: Optional[AsyncSession] = None,
    tenant_id: Optional[str] = None,
) -> Decimal:
    """
    Calculate monthly revenue using the property's local timezone.

    Reservations are included according to their local
    check-in date, and results are isolated by tenant.

    Monetary amounts are summed before rounding.
    """

    if not property_id:
        raise ValueError("Property ID is required")

    if not tenant_id:
        raise ValueError("Tenant ID is required")

    if not 1 <= month <= 12:
        raise ValueError("Month must be between 1 and 12")

    # Query the property's timezone with tenant isolation.
    timezone_query = text("""
        SELECT timezone
        FROM properties
        WHERE id = :property_id
          AND tenant_id = :tenant_id
    """)

    # Aggregate original NUMERIC values before rounding.
    revenue_query = text("""
        SELECT COALESCE(SUM(total_amount), 0)
        FROM reservations
        WHERE property_id = :property_id
          AND tenant_id = :tenant_id
          AND check_in_date >= :start_date
          AND check_in_date < :end_date
    """)

    async def execute_query(session: AsyncSession) -> Decimal:

        # Step 1: Retrieve the property's timezone.
        timezone_result = await session.execute(
            timezone_query,
            {
                "property_id": property_id,
                "tenant_id": tenant_id,
            },
        )

        timezone_name = timezone_result.scalar_one_or_none()

        if timezone_name is None:
            raise LookupError(
                "Property not found for the specified tenant"
            )

        # Step 2: Resolve the property's local timezone.
        try:
            property_timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            logger.error(
                "Invalid timezone configured for property %s",
                property_id,
            )
            raise

        # Step 3: Build local calendar-month boundaries.
        start_local = datetime(
            year, month, 1,
            tzinfo=property_timezone,
        )

        if month == 12:
            end_local = datetime(
                year + 1, 1, 1,
                tzinfo=property_timezone,
            )
        else:
            end_local = datetime(
                year, month + 1, 1,
                tzinfo=property_timezone,
            )

        # Step 4: Convert boundaries to UTC.
        start_utc = start_local.astimezone(timezone.utc)
        end_utc = end_local.astimezone(timezone.utc)

        # Step 5: Query reservations for that UTC interval.
        result = await session.execute(
            revenue_query,
            {
                "property_id": property_id,
                "tenant_id": tenant_id,
                "start_date": start_utc,
                "end_date": end_utc,
            },
        )

        total = result.scalar_one()

        # Step 6: Round once, after summing all amounts.
        return Decimal(str(total)).quantize(
            Decimal("0.01")
        )

    try:
        # Reuse an existing session if provided.
        if db_session is not None:
            return await execute_query(db_session)

        # Otherwise use the shared database pool.
        if db_pool.session_factory is None:
            await db_pool.initialize()

        async with db_pool.get_session() as session:
            return await execute_query(session)

    except Exception:
        logger.exception(
            "Monthly revenue calculation failed for "
            "property %s, tenant %s, month %s, year %s",
            property_id,
            tenant_id,
            month,
            year,
        )
        raise


async def calculate_total_revenue(
    property_id: str,
    tenant_id: str,
) -> Dict[str, Any]:
    """
    Aggregate total reservation revenue for a property
    within the specified tenant.

    Database errors are propagated instead of returning
    misleading mock financial data.
    """

    if not property_id:
        raise ValueError("Property ID is required")

    if not tenant_id:
        raise ValueError("Tenant ID is required")

    query = text("""
        SELECT
            COALESCE(SUM(total_amount), 0) AS total_revenue,
            COUNT(*) AS reservation_count
        FROM reservations
        WHERE property_id = :property_id
          AND tenant_id = :tenant_id
    """)

    try:
        if db_pool.session_factory is None:
            await db_pool.initialize()

        async with db_pool.get_session() as session:
            result = await session.execute(
                query,
                {
                    "property_id": property_id,
                    "tenant_id": tenant_id,
                },
            )

            row = result.one()

            total_revenue = Decimal(
                str(row.total_revenue)
            ).quantize(Decimal("0.01"))

            return {
                "property_id": property_id,
                "tenant_id": tenant_id,
                "total": str(total_revenue),
                "currency": "USD",
                "count": row.reservation_count,
            }

    except Exception:
        logger.exception(
            "Total revenue calculation failed for property %s",
            property_id,
        )
        raise
