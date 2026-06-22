"""School (client) service layer — admin management with proper error propagation.

Site admins use this service to manage schools. Every method either returns
a typed result or raises a well-defined AppError subclass.
"""

import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    DuplicateError,
    NotFoundError,
    ValidationError,
)
from app.db.engine import SchoolTable, get_session
from app.models.school import (
    SchoolCreate,
    SchoolListResponse,
    SchoolPlan,
    SchoolResponse,
    SchoolStatus,
    SchoolUpdate,
)

logger = logging.getLogger("josetechmanage.services.school")


class SchoolService:
    """Manages CRUD operations for schools (clients) by site admin."""

    async def create_school(self, data: SchoolCreate) -> SchoolResponse:
        """Register a new school.

        Raises:
            DuplicateError: If the email is already registered.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            school = SchoolTable(
                name=data.name,
                email=data.email,
                phone=data.phone,
                address=data.address,
                status=SchoolStatus.PENDING.value,
                plan=data.plan.value,
                max_students=data.max_students,
                max_teachers=data.max_teachers,
            )
            session.add(school)
            try:
                await session.flush()
            except IntegrityError as exc:
                logger.warning("Duplicate school email: %s", data.email)
                raise DuplicateError(
                    resource="School", field="email", value=data.email
                ) from exc

            await session.refresh(school)
            logger.info("Created school id=%d name='%s'", school.id, school.name)
            return self._to_response(school)

    async def get_school(self, school_id: int) -> SchoolResponse:
        """Retrieve a single school by ID.

        Raises:
            NotFoundError: If no school exists with the given ID.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(
                select(SchoolTable).where(SchoolTable.id == school_id)
            )
            school = result.scalar_one_or_none()
            if school is None:
                raise NotFoundError(resource="School", resource_id=school_id)
            return self._to_response(school)

    async def list_schools(
        self,
        status: SchoolStatus | None = None,
        plan: SchoolPlan | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> SchoolListResponse:
        """List all schools with optional filters.

        Raises:
            ValidationError: If pagination params are invalid.
            DatabaseError: On unexpected DB failures.
        """
        if limit < 1 or limit > 200:
            raise ValidationError(
                detail="limit must be between 1 and 200", field="limit"
            )
        if offset < 0:
            raise ValidationError(
                detail="offset must be non-negative", field="offset"
            )

        async with get_session() as session:
            query = select(SchoolTable)
            count_query = select(func.count(SchoolTable.id))

            if status is not None:
                query = query.where(SchoolTable.status == status.value)
                count_query = count_query.where(
                    SchoolTable.status == status.value
                )
            if plan is not None:
                query = query.where(SchoolTable.plan == plan.value)
                count_query = count_query.where(
                    SchoolTable.plan == plan.value
                )
            if search:
                pattern = f"%{search}%"
                query = query.where(SchoolTable.name.ilike(pattern))
                count_query = count_query.where(
                    SchoolTable.name.ilike(pattern)
                )

            total_result = await session.execute(count_query)
            total = total_result.scalar() or 0

            query = query.offset(offset).limit(limit).order_by(
                SchoolTable.created_at.desc()
            )
            result = await session.execute(query)
            schools = result.scalars().all()

            return SchoolListResponse(
                schools=[self._to_response(s) for s in schools],
                total=total,
            )

    async def update_school(
        self, school_id: int, data: SchoolUpdate
    ) -> SchoolResponse:
        """Update a school's details.

        Raises:
            NotFoundError: If the school does not exist.
            ValidationError: If status transition is invalid.
            DuplicateError: If the new email is already taken.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(
                select(SchoolTable).where(SchoolTable.id == school_id)
            )
            school = result.scalar_one_or_none()
            if school is None:
                raise NotFoundError(resource="School", resource_id=school_id)

            if data.status is not None:
                self._validate_status_transition(
                    current=SchoolStatus(school.status), target=data.status
                )

            update_fields = data.model_dump(exclude_unset=True)
            for field, value in update_fields.items():
                if value is not None:
                    if isinstance(value, (SchoolStatus, SchoolPlan)):
                        setattr(school, field, value.value)
                    else:
                        setattr(school, field, value)

            try:
                await session.flush()
            except IntegrityError as exc:
                logger.warning(
                    "Duplicate email on update school_id=%d", school_id
                )
                raise DuplicateError(
                    resource="School",
                    field="email",
                    value=data.email or "",
                ) from exc

            await session.refresh(school)
            logger.info(
                "Updated school id=%d fields=%s",
                school_id,
                list(update_fields.keys()),
            )
            return self._to_response(school)

    async def delete_school(self, school_id: int) -> None:
        """Delete a school permanently.

        Raises:
            NotFoundError: If the school does not exist.
            ValidationError: If the school is still active (must deactivate first).
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(
                select(SchoolTable).where(SchoolTable.id == school_id)
            )
            school = result.scalar_one_or_none()
            if school is None:
                raise NotFoundError(resource="School", resource_id=school_id)

            if school.status == SchoolStatus.ACTIVE.value:
                raise ValidationError(
                    detail="Cannot delete an active school; deactivate it first",
                    field="status",
                )

            await session.delete(school)
            logger.info("Deleted school id=%d", school_id)

    async def activate_school(self, school_id: int) -> SchoolResponse:
        """Activate a pending or suspended school.

        Raises:
            NotFoundError: If the school does not exist.
            ValidationError: If the school cannot be activated from its current status.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(
                select(SchoolTable).where(SchoolTable.id == school_id)
            )
            school = result.scalar_one_or_none()
            if school is None:
                raise NotFoundError(resource="School", resource_id=school_id)

            current = SchoolStatus(school.status)
            if current not in (SchoolStatus.PENDING, SchoolStatus.SUSPENDED):
                raise ValidationError(
                    detail=(
                        f"Cannot activate school with status '{current.value}'; "
                        "only 'pending' or 'suspended' schools can be activated"
                    ),
                    field="status",
                )

            school.status = SchoolStatus.ACTIVE.value
            await session.flush()
            await session.refresh(school)
            logger.info("Activated school id=%d", school_id)
            return self._to_response(school)

    async def suspend_school(self, school_id: int) -> SchoolResponse:
        """Suspend an active school.

        Raises:
            NotFoundError: If the school does not exist.
            ValidationError: If the school is not currently active.
            DatabaseError: On unexpected DB failures.
        """
        async with get_session() as session:
            result = await session.execute(
                select(SchoolTable).where(SchoolTable.id == school_id)
            )
            school = result.scalar_one_or_none()
            if school is None:
                raise NotFoundError(resource="School", resource_id=school_id)

            if school.status != SchoolStatus.ACTIVE.value:
                raise ValidationError(
                    detail="Only active schools can be suspended",
                    field="status",
                )

            school.status = SchoolStatus.SUSPENDED.value
            await session.flush()
            await session.refresh(school)
            logger.info("Suspended school id=%d", school_id)
            return self._to_response(school)

    @staticmethod
    def _validate_status_transition(
        current: SchoolStatus, target: SchoolStatus
    ) -> None:
        """Enforce valid school status transitions.

        Raises:
            ValidationError: If the transition is not allowed.
        """
        allowed: dict[SchoolStatus, set[SchoolStatus]] = {
            SchoolStatus.PENDING: {SchoolStatus.ACTIVE, SchoolStatus.DEACTIVATED},
            SchoolStatus.ACTIVE: {SchoolStatus.SUSPENDED, SchoolStatus.DEACTIVATED},
            SchoolStatus.SUSPENDED: {SchoolStatus.ACTIVE, SchoolStatus.DEACTIVATED},
            SchoolStatus.DEACTIVATED: set(),
        }

        if target not in allowed.get(current, set()):
            raise ValidationError(
                detail=(
                    f"Cannot transition school from '{current.value}' "
                    f"to '{target.value}'"
                ),
                field="status",
            )

    @staticmethod
    def _to_response(school: SchoolTable) -> SchoolResponse:
        return SchoolResponse(
            id=school.id,
            name=school.name,
            email=school.email,
            phone=school.phone,
            address=school.address,
            status=school.status,
            plan=school.plan,
            max_students=school.max_students,
            max_teachers=school.max_teachers,
            created_at=school.created_at,
            updated_at=school.updated_at,
        )
