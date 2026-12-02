import asyncio
import logging

from backend.bot.runtime import create_bot, create_dispatcher


async def main() -> None:
    await create_dispatcher().start_polling(create_bot())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
