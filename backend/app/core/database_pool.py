
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker,
)
import logging

from ..config import settings

logger = logging.getLogger(__name__)


class DatabasePool:
    def __init__(self):
        self.engine = None
        self.session_factory = None

    async def initialize(self):
        """Initialize and verify the database connection pool."""
        try:
            # Use the configured PostgreSQL URL with asyncpg.
            database_url = settings.database_url.replace(
                "postgresql://",
                "postgresql+asyncpg://",
                1,
            )

            self.engine = create_async_engine(
                database_url,
                pool_size=20,
                max_overflow=30,
                pool_pre_ping=True,
                pool_recycle=3600,
                echo=False,
            )

            # Verify the database is reachable.
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))

            self.session_factory = async_sessionmaker(
                bind=self.engine,
                class_=AsyncSession,
                expire_on_commit=False,
            )

            logger.info("Database connection pool initialized")

        except Exception:
            logger.exception("Database pool initialization failed")

            if self.engine is not None:
                await self.engine.dispose()

            self.engine = None
            self.session_factory = None
            raise

    async def close(self):
        """Close database connections."""
        if self.engine is not None:
            await self.engine.dispose()
            self.engine = None
            self.session_factory = None

    def get_session(self) -> AsyncSession:
        """Create an asynchronous database session."""
        if self.session_factory is None:
            raise RuntimeError("Database pool not initialized")

        return self.session_factory()


db_pool = DatabasePool()


async def get_db_session():
    """FastAPI dependency providing a database session."""
    async with db_pool.get_session() as session:
        yield session
