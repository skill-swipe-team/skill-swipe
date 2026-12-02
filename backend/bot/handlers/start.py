import asyncpg
from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.types import CallbackQuery, Message

from backend.bot.screens import consent_prompt, edit_screen, screen_for
from backend.repositories import users

DECLINED = (
    "Согласие не принято. Для использования SkillSwipe необходимо принять "
    "условия обработки данных. Чтобы начать заново, отправь /start."
)


async def consent_handler(callback: CallbackQuery, db_pool: asyncpg.Pool) -> None:
    await callback.answer()
    message = callback.message
    if not isinstance(message, Message) or message.chat.id != callback.from_user.id:
        return

    telegram_id = callback.from_user.id
    if callback.data == "consent:accept":
        prompt = consent_prompt()
        if not prompt or message.text != prompt:
            await edit_screen(
                message,
                ("Чтобы увидеть актуальные условия регистрации, отправь /start.", None),
            )
            return
        await users.accept_consent(db_pool, telegram_id, callback.from_user.username)

    user = await users.get_user(db_pool, telegram_id)
    if callback.data == "consent:decline" and (
        user is None or user["consent_at"] is None
    ):
        await edit_screen(message, (DECLINED, None))
    else:
        await edit_screen(message, screen_for(user))


def create_start_router() -> Router:
    router = Router()
    router.callback_query.register(
        consent_handler,
        F.data.in_({"consent:accept", "consent:decline"}),
        F.message.chat.type == ChatType.PRIVATE,
    )
    return router
