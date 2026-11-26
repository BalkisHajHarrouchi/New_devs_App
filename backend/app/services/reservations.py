import logging
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database_pool import db_pool

logger = logging.getLogger(__name__)

MONEY_QUANTUM = Decimal("0.01")
# Financial reports round an aggregated amount to cents using half-up rounding.
MONEY_ROUNDING = ROUND_HALF_UP


def validate_reporting_period(month: Optional[int], year: Optional[int]) -> None:
    """Require a complete, valid calendar month when a period is supplied."""
    if (month is None) != (year is None):
        raise ValueError("Month and year must be provided together")
    if month is not None and not 1 <= month <= 12:
        raise ValueError("Month must be between 1 and 12")
    # December needs a local boundary on 1 January of the following year.
    if year is not None and not 1 <= year <= 9998:
        raise ValueError("Year must be between 1 and 9998")


def round_revenue(total: Decimal) -> Decimal:
    """Round only the final aggregate to cents using the documented half-up policy."""
    return total.quantize(MONEY_QUANTUM, rounding=MONEY_ROUNDING)


def monthly_utc_boundaries(
    year: int,
    month: int,
    timezone_name: str,
) -> Tuple[datetime, datetime]:
    """Return inclusive/exclusive UTC boundaries for a property's local month."""
    validate_reporting_period(month, year)
    try:
        property_timezone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        logger.error("Invalid property timezone: %s", timezone_name)
        raise

    start_local = datetime(year, month, 1, tzinfo=property_timezone)
    if month == 12:
        end_local = datetime(year + 1, 1, 1, tzinfo=property_timezone)
    else:
        end_local = datetime(year, month + 1, 1, tzinfo=property_timezone)

    return (
        start_local.astimezone(timezone.utc),
        end_local.astimezone(timezone.utc),
    )


async def _calculate_revenue_summary(
    session: AsyncSession,
    property_id: str,
    tenant_id: str,
    month: Optional[int],
    year: Optional[int],
) -> Dict[str, Any]:
    """Aggregate an all-time or local-calendar-month revenue summary."""
    params: Dict[str, Any] = {
        "property_id": property_id,
        "tenant_id": tenant_id,
    }
    period_filter = ""

    if month is not None:
        timezone_result = await session.execute(
            text("""
                SELECT timezone
                FROM properties
                WHERE id = :property_id
                  AND tenant_id = :tenant_id
            """),
            params,
        )
        timezone_name = timezone_result.scalar_one_or_none()
        if timezone_name is None:
            raise LookupError("Property not found for the specified tenant")

        start_date, end_date = monthly_utc_boundaries(year, month, timezone_name)
        params.update(start_date=start_date, end_date=end_date)
        period_filter = """
          AND check_in_date >= :start_date
          AND check_in_date < :end_date
        """

    result = await session.execute(
        text(f"""
            SELECT
                COALESCE(SUM(total_amount), 0) AS total_revenue,
                COUNT(*) AS reservation_count
            FROM reservations
            WHERE property_id = :property_id
              AND tenant_id = :tenant_id
              {period_filter}
        """),
        params,
    )
    row = result.one()
    total_revenue = round_revenue(Decimal(str(row.total_revenue)))

    return {
        "property_id": property_id,
        "tenant_id": tenant_id,
        "total": str(total_revenue),
        "currency": "USD",
        "count": row.reservation_count,
    }


async def calculate_total_revenue(
    property_id: str,
    tenant_id: str,
    month: Optional[int] = None,
    year: Optional[int] = None,
    db_session: Optional[AsyncSession] = None,
) -> Dict[str, Any]:
    """
    Aggregate reservation revenue and count for all time or a local calendar month.

    Values remain PostgreSQL NUMERIC/Decimal until the final aggregate has been
    rounded to cents with ROUND_HALF_UP. Database failures are propagated.
    """
    if not property_id:
        raise ValueError("Property ID is required")
    if not tenant_id:
        raise ValueError("Tenant ID is required")
    validate_reporting_period(month, year)

    try:
        if db_session is not None:
            return await _calculate_revenue_summary(
                db_session, property_id, tenant_id, month, year
            )

        if db_pool.session_factory is None:
            await db_pool.initialize()

        async with db_pool.get_session() as session:
            return await _calculate_revenue_summary(
                session, property_id, tenant_id, month, year
            )
    except Exception:
        logger.exception(
            "Revenue calculation failed for property %s, tenant %s",
            property_id,
            tenant_id,
        )
        raise


async def calculate_monthly_revenue(
    property_id: str,
    month: int,
    year: int,
    db_session: Optional[AsyncSession] = None,
    tenant_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Calculate the tenant property summary for the property's local month."""
    if tenant_id is None:
        raise ValueError("Tenant ID is required")

    return await calculate_total_revenue(
        property_id,
        tenant_id,
        month=month,
        year=year,
        db_session=db_session,
    )
