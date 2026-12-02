import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from dotenv import load_dotenv

from backend.bot.handlers.menu import create_menu_router
from backend.bot.handlers.start import create_start_router


def create_bot() -> Bot:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN не найден в .env")
    return Bot(
        token, session=AiohttpSession(proxy=os.getenv("TELEGRAM_PROXY_URL") or None)
    )


def create_dispatcher(db_pool: asyncpg.Pool) -> Dispatcher:
    dp = Dispatcher(db_pool=db_pool)
    dp.include_router(create_start_router())
    dp.include_router(create_menu_router())
    return dp


@asynccontextmanager
async def polling(db_pool: asyncpg.Pool) -> AsyncIterator[None]:
    async with create_bot() as bot:
        await bot.me()
        dp = create_dispatcher(db_pool)
        task = asyncio.create_task(
            dp.start_polling(bot, handle_signals=False, close_bot_session=False)
        )
        # Let the dispatcher enter its polling loop before shutdown can be requested.
        await asyncio.sleep(0)
        try:
            if task.done():
                await task
            yield
        finally:
            if not task.done():
                await dp.stop_polling()
            await task
