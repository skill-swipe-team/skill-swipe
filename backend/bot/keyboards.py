import os

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from yarl import URL

MODE_LABELS = {"expert": "Ищу проект 🚀", "owner": "Ищу экспертов 👥"}
SECTIONS = {"profile": "Профиль", "feed": "Лента", "matches": "Мэтчи"}


def button(text: str, action: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=action)


def vertical(*buttons: InlineKeyboardButton) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[item] for item in buttons])


def consent_keyboard() -> InlineKeyboardMarkup:
    return vertical(
        button("✅ Принимаю", "consent:accept"),
        button("❌ Отказываюсь", "consent:decline"),
    )


def mode_keyboard() -> InlineKeyboardMarkup:
    return vertical(
        button("🚀 Ищу проект", "mode:expert"), button("👥 Ищу экспертов", "mode:owner")
    )


def back_button() -> InlineKeyboardButton:
    return button("⬅️ Главное меню", "menu:home")


def open_button(section: str | None = None) -> InlineKeyboardButton:
    label = (
        f"Открыть раздел «{SECTIONS[section]}»" if section else "📱 Открыть SkillSwipe"
    )
    try:
        url = URL(os.getenv("MINI_APP_URL", "").strip())
        if url.scheme == "https" and url.host and not url.user:
            if section:
                url = url.update_query(section=section)
            return InlineKeyboardButton(text=label, web_app=WebAppInfo(url=str(url)))
    except ValueError:
        pass
    return button(label, "menu:unavailable")


def menu_keyboard() -> InlineKeyboardMarkup:
    return vertical(
        open_button(),
        button("🔄 Сменить режим", "menu:mode"),
        button("❓ Помощь", "menu:help"),
    )
