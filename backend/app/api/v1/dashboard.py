
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from typing import Dict, Any

from app.core.database_pool import db_pool
from app.services.cache import get_revenue_summary
from app.core.auth import authenticate_request as get_current_user

router = APIRouter()


async def _require_tenant_property(
    property_id: str,
    tenant_id: str,
) -> None:
    """Raise 404 unless the property belongs to the authenticated tenant."""
    query = text("""
        SELECT 1
        FROM properties
        WHERE id = :property_id
          AND tenant_id = :tenant_id
    """)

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

        if result.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=404,
                detail="Property not found",
            )


@router.get("/dashboard/properties")
async def get_dashboard_properties(
    current_user: dict = Depends(get_current_user),
) -> Dict[str, Any]:
    """Return the authenticated tenant's property IDs and display names."""
    tenant_id = getattr(current_user, "tenant_id", None)

    if not tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Tenant context is required",
        )

    query = text("""
        SELECT id, name
        FROM properties
        WHERE tenant_id = :tenant_id
        ORDER BY name
    """)

    if db_pool.session_factory is None:
        await db_pool.initialize()

    async with db_pool.get_session() as session:
        result = await session.execute(query, {"tenant_id": tenant_id})
        items = [dict(row) for row in result.mappings().all()]

    return {"items": items}


@router.get("/dashboard/summary")
async def get_dashboard_summary(
    property_id: str,
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = Query(default=None, ge=1, le=9998),
    current_user: dict = Depends(get_current_user),
) -> Dict[str, Any]:

    # Reject requests without a valid tenant context.
    tenant_id = getattr(current_user, "tenant_id", None)

    if not tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Tenant context is required",
        )

    if (month is None) != (year is None):
        raise HTTPException(
            status_code=422,
            detail="Month and year must be provided together",
        )

    # Validate ownership before reading or populating the revenue cache.
    await _require_tenant_property(property_id, tenant_id)

    revenue_data = await get_revenue_summary(
        property_id,
        tenant_id,
        month=month,
        year=year,
    )

    return {
        "property_id": revenue_data["property_id"],
        "total_revenue": revenue_data["total"],
        "currency": revenue_data["currency"],
        "reservations_count": revenue_data["count"],
    }
