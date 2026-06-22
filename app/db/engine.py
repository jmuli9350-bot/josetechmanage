"""Database engine and session management with proper error handling."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import Column, DateTime, Float, Integer, String, func
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.exceptions import DatabaseConnectionError, DatabaseError

logger = logging.getLogger("josetechmanage.db")

DATABASE_URL = "sqlite+aiosqlite:///./josetechmanage.db"

engine = create_async_engine(DATABASE_URL, echo=False)
async_session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class AssetTable(Base):
    __tablename__ = "assets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    category = Column(String(50), nullable=False)
    status = Column(String(50), nullable=False, default="active")
    serial_number = Column(String(100), nullable=False, unique=True)
    assigned_to = Column(String(100), nullable=True)
    location = Column(String(200), nullable=True)
    purchase_cost = Column(Float, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class SchoolTable(Base):
    __tablename__ = "schools"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False)
    email = Column(String(200), nullable=False, unique=True)
    phone = Column(String(20), nullable=True)
    address = Column(String(500), nullable=True)
    status = Column(String(50), nullable=False, default="pending")
    plan = Column(String(50), nullable=False, default="free")
    max_students = Column(Integer, nullable=False, default=100)
    max_teachers = Column(Integer, nullable=False, default=20)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


async def init_db() -> None:
    """Create all tables. Raises DatabaseConnectionError if the DB is unreachable."""
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database initialized successfully")
    except OperationalError as exc:
        logger.error("Failed to connect to database: %s", exc)
        raise DatabaseConnectionError() from exc
    except SQLAlchemyError as exc:
        logger.error("Unexpected database error during init: %s", exc)
        raise DatabaseError(
            operation="init_db", detail="Failed to initialize database schema"
        ) from exc


@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield a database session with automatic rollback on error.

    Raises:
        DatabaseConnectionError: If the database is unreachable.
        DatabaseError: If an unexpected SQLAlchemy error occurs.
    """
    session = async_session_factory()
    try:
        yield session
        await session.commit()
    except OperationalError as exc:
        await session.rollback()
        logger.error("Database connection lost during session: %s", exc)
        raise DatabaseConnectionError() from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        logger.error("Database error during session: %s", exc)
        raise DatabaseError(operation="session", detail=str(exc)) from exc
    finally:
        await session.close()
