import asyncio
import logging

from backend.bot.runtime import create_bot, create_dispatcher
from backend.database import database_pool


async def main() -> None:
    async with database_pool() as pool:
        await create_dispatcher(pool).start_polling(create_bot())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
