from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message


async def start_handler(message: Message) -> None:
    await message.answer(
        "Привет! 👋\n\n"
        "Добро пожаловать в SkillSwipe!\n\n"
        "Здесь ты сможешь найти стартап для участия "
        "или собрать команду для собственного проекта.\n\n"
        "Скоро здесь появится кнопка открытия приложения!"
    )


def create_start_router() -> Router:
    router = Router()
    router.message.register(start_handler, CommandStart())
    return router
