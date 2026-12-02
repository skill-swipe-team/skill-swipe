import asyncpg
from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

from backend.bot.keyboards import SECTIONS
from backend.bot.screens import edit_screen, screen_for
from backend.repositories import users


async def command_handler(
    message: Message, command: CommandObject, db_pool: asyncpg.Pool
) -> None:
    user = await users.get_user(db_pool, message.chat.id)
    text, markup = screen_for(user, command.command)
    await message.answer(text, reply_markup=markup)


async def navigate(callback: CallbackQuery, db_pool: asyncpg.Pool) -> None:
    await callback.answer()
    message = callback.message
    if not isinstance(message, Message) or message.chat.id != callback.from_user.id:
        return
    kind, action = callback.data.split(":", 1)
    if kind == "mode":
        await users.set_active_mode(db_pool, message.chat.id, action)
        action = "home"
    user = await users.get_user(db_pool, message.chat.id)
    await edit_screen(message, screen_for(user, action))


def create_menu_router() -> Router:
    router = Router()
    router.message.register(
        command_handler,
        Command("start", "menu", "help", *SECTIONS),
        F.chat.type == ChatType.PRIVATE,
    )
    router.callback_query.register(
        navigate,
        F.data.in_(
            {
                "mode:expert",
                "mode:owner",
                "menu:home",
                "menu:mode",
                "menu:help",
                "menu:unavailable",
            }
        ),
        F.message.chat.type == ChatType.PRIVATE,
    )
    return router
