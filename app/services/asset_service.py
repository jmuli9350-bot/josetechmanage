"""Asset service layer — business logic with proper error propagation.

Every public method either returns a result or raises a well-typed AppError
subclass. No errors are silently swallowed; unexpected exceptions are wrapped
in DatabaseError so the middleware can produce a consistent API response.
"""

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    DuplicateError,
    NotFoundError,
    ValidationError,
)
from app.db.engine import AssetTable, get_session
from app.models.asset import AssetCreate, AssetResponse, AssetStatus, AssetUpdate

logger = logging.getLogger("josetechmanage.services.asset")


class AssetService:
    """Manages CRUD operations for tech assets."""

    async def create_asset(self, data: AssetCreate) -> AssetResponse:
        """Create a new asset.

        Raises:
            DuplicateError: If the serial_number is already taken.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            asset = AssetTable(
                name=data.name,
                category=data.category.value,
                status=AssetStatus.ACTIVE.value,
                serial_number=data.serial_number,
                assigned_to=data.assigned_to,
                location=data.location,
                purchase_cost=data.purchase_cost,
            )
            session.add(asset)
            try:
                await session.flush()
            except IntegrityError as exc:
                logger.warning("Duplicate serial_number attempted: %s", data.serial_number)
                raise DuplicateError(
                    resource="Asset", field="serial_number", value=data.serial_number
                ) from exc

            await session.refresh(asset)
            logger.info("Created asset id=%d name='%s'", asset.id, asset.name)
            return self._to_response(asset)

    async def get_asset(self, asset_id: int) -> AssetResponse:
        """Retrieve a single asset by ID.

        Raises:
            NotFoundError: If no asset exists with the given ID.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(select(AssetTable).where(AssetTable.id == asset_id))
            asset = result.scalar_one_or_none()
            if asset is None:
                raise NotFoundError(resource="Asset", resource_id=asset_id)
            return self._to_response(asset)

    async def list_assets(self, status: AssetStatus | None = None) -> list[AssetResponse]:
        """List all assets, optionally filtered by status.

        Raises:
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            query = select(AssetTable)
            if status is not None:
                query = query.where(AssetTable.status == status.value)
            result = await session.execute(query)
            assets = result.scalars().all()
            return [self._to_response(a) for a in assets]

    async def update_asset(self, asset_id: int, data: AssetUpdate) -> AssetResponse:
        """Update an existing asset's mutable fields.

        Raises:
            NotFoundError: If the asset does not exist.
            ValidationError: If trying to transition to an invalid status.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(select(AssetTable).where(AssetTable.id == asset_id))
            asset = result.scalar_one_or_none()
            if asset is None:
                raise NotFoundError(resource="Asset", resource_id=asset_id)

            if data.status is not None:
                self._validate_status_transition(
                    current=AssetStatus(asset.status), target=data.status
                )

            update_fields = data.model_dump(exclude_unset=True)
            for field, value in update_fields.items():
                if value is not None:
                    setattr(asset, field, value.value if isinstance(value, AssetStatus) else value)

            await session.flush()
            await session.refresh(asset)
            logger.info("Updated asset id=%d fields=%s", asset_id, list(update_fields.keys()))
            return self._to_response(asset)

    async def delete_asset(self, asset_id: int) -> None:
        """Delete an asset by ID.

        Raises:
            NotFoundError: If the asset does not exist.
            ValidationError: If the asset is in ACTIVE status (must retire first).
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(select(AssetTable).where(AssetTable.id == asset_id))
            asset = result.scalar_one_or_none()
            if asset is None:
                raise NotFoundError(resource="Asset", resource_id=asset_id)

            if asset.status == AssetStatus.ACTIVE.value:
                raise ValidationError(
                    detail="Cannot delete an active asset; retire it first",
                    field="status",
                )

            await session.delete(asset)
            logger.info("Deleted asset id=%d", asset_id)

    @staticmethod
    def _validate_status_transition(current: AssetStatus, target: AssetStatus) -> None:
        """Enforce valid status transitions.

        Raises:
            ValidationError: If the transition is not allowed.
        """
        allowed_transitions: dict[AssetStatus, set[AssetStatus]] = {
            AssetStatus.PROVISIONING: {AssetStatus.ACTIVE},
            AssetStatus.ACTIVE: {AssetStatus.MAINTENANCE, AssetStatus.RETIRED},
            AssetStatus.MAINTENANCE: {AssetStatus.ACTIVE, AssetStatus.RETIRED},
            AssetStatus.RETIRED: set(),
        }

        if target not in allowed_transitions.get(current, set()):
            raise ValidationError(
                detail=f"Cannot transition from '{current.value}' to '{target.value}'",
                field="status",
            )

    @staticmethod
    def _to_response(asset: AssetTable) -> AssetResponse:
        return AssetResponse(
            id=asset.id,
            name=asset.name,
            category=asset.category,
            status=asset.status,
            serial_number=asset.serial_number,
            assigned_to=asset.assigned_to,
            location=asset.location,
            purchase_cost=asset.purchase_cost,
            created_at=asset.created_at,
            updated_at=asset.updated_at,
        )
