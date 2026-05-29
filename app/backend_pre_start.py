import logging
import asyncio

from tenacity import after_log, before_log, retry, stop_after_attempt, wait_fixed
from motor.motor_asyncio import AsyncIOMotorClient

from app.core.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

max_tries = 60 * 5  # 5 minutes
wait_seconds = 1


@retry(
    stop=stop_after_attempt(max_tries),
    wait=wait_fixed(wait_seconds),
    before=before_log(logger, logging.INFO),
    after=after_log(logger, logging.WARN),
)
async def init_mongodb() -> None:
    try:
        # Test MongoDB connection
        client = AsyncIOMotorClient(settings.MONGODB_URL)
        # Try to ping the database to check if it's awake
        await client.admin.command('ping')
        logger.info("MongoDB connection successful")
        client.close()
    except Exception as e:
        logger.error(f"MongoDB connection failed: {e}")
        raise e


async def main() -> None:
    logger.info("Initializing service")
    await init_mongodb()
    logger.info("Service finished initializing")


if __name__ == "__main__":
    asyncio.run(main())
