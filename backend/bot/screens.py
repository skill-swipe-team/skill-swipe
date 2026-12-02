import os

import asyncpg
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, Message

from backend.bot import keyboards

WELCOME = (
    "Привет! 👋\n\nДобро пожаловать в SkillSwipe!\n\n"
    "Здесь ты сможешь найти интересный стартап или собрать команду "
    "для собственного проекта."
)


def consent_prompt() -> str | None:
    agreement = os.getenv("CONSENT_URL")
    policy = os.getenv("PRIVACY_POLICY_URL")
    if agreement and policy:
        return (
            f"{WELCOME}\n\nДля использования сервиса ознакомься с условиями "
            "обработки персональных данных и дай согласие.\n\n"
            f"Согласие на обработку данных: {agreement}\n"
            f"📄 Политика конфиденциальности: {policy}"
        )
    if os.getenv("TELEGRAM_CONSENT_DEMO") == "1":
        return (
            f"{WELCOME}\n\nТестовая регистрация для разработки. "
            "При нажатии «Принимаю» бот сохранит твой Telegram ID, "
            "username (если он есть) и время нажатия в тестируемой базе."
        )
    return None


Screen = tuple[str, InlineKeyboardMarkup | None]
MODE_PROMPT = (
    "Отлично! 🎉\nТеперь выбери, что ты хочешь делать в SkillSwipe.\n"
    "Ты сможешь изменить свой выбор в любой момент."
)
UNAVAILABLE = "SkillSwipe Mini App пока находится в разработке."


def screen_for(user: asyncpg.Record | None, action: str = "home") -> Screen:
    if user is None or user["consent_at"] is None:
        if prompt := consent_prompt():
            return prompt, keyboards.consent_keyboard()
        return f"{WELCOME}\n\nРегистрация откроется после публикации документов.", None

    mode = user["active_mode"]
    if mode not in keyboards.MODE_LABELS or action == "mode":
        return MODE_PROMPT, keyboards.mode_keyboard()
    if action == "help":
        return (
            (
                "SkillSwipe помогает найти стартап или собрать команду для проекта.\n\n"
                "/menu — открыть меню и сменить режим\n"
                "/profile — профиль\n/feed — лента\n/matches — мэтчи\n/help — справка"
            ),
            keyboards.vertical(keyboards.back_button()),
        )
    if action == "unavailable":
        return UNAVAILABLE, keyboards.vertical(keyboards.back_button())
    if action in keyboards.SECTIONS:
        launch = keyboards.open_button(action)
        if launch.web_app:
            return keyboards.SECTIONS[action], keyboards.vertical(
                launch, keyboards.back_button()
            )
        return UNAVAILABLE, keyboards.vertical(keyboards.back_button())
    return (
        f"Главное меню SkillSwipe ✨\nТвой текущий режим: {keyboards.MODE_LABELS[mode]}\n\nВыбери действие:",
        keyboards.menu_keyboard(),
    )


async def edit_screen(message: Message, screen: Screen) -> None:
    text, markup = screen
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in exc.message:
            raise
