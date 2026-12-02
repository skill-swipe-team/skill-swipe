import asyncio
from unittest.mock import AsyncMock

import asyncpg
import pytest
from aiogram import Bot
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage
from aiogram.types import Update

from backend.bot.handlers.start import DECLINED
from backend.bot.runtime import create_dispatcher
from backend.bot.screens import MODE_PROMPT, UNAVAILABLE


@pytest.fixture
def chat(monkeypatch):
    for key in ("CONSENT_URL", "PRIVACY_POLICY_URL", "MINI_APP_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TELEGRAM_CONSENT_DEMO", "1")
    pool = AsyncMock(spec=asyncpg.Pool)
    pool.fetchrow.return_value = None
    bot = Bot("100:local-test")
    send = AsyncMock()
    monkeypatch.setattr(bot.session, "make_request", send)
    dp = create_dispatcher(pool)
    actor = {"id": 91234, "is_bot": False, "first_name": "Test"}

    def update(text="/start", action=None, chat_type="private"):
        send.reset_mock()
        message = {
            "message_id": 1,
            "chat": {"id": actor["id"], "type": chat_type},
            "from": actor,
            "date": 1,
            "text": text,
        }
        event = {"message": message}
        if action:
            event = {
                "callback_query": {
                    "id": "test",
                    "from": actor,
                    "chat_instance": "test",
                    "data": action,
                    "message": message,
                }
            }
        asyncio.run(
            dp.feed_update(bot, Update.model_validate({"update_id": 1, **event}))
        )
        return [call.args[1] for call in send.await_args_list]

    return update, pool


def test_accept_and_repeat_start(chat):
    update, pool = chat
    (prompt,) = update()
    assert isinstance(prompt, SendMessage)
    assert [
        [b.callback_data for b in row] for row in prompt.reply_markup.inline_keyboard
    ] == [["consent:accept"], ["consent:decline"]]
    pool.execute.assert_not_awaited()

    pool.fetchrow.return_value = {"consent_at": "accepted", "active_mode": None}
    answer, edit = update(prompt.text, "consent:accept")
    assert isinstance(answer, AnswerCallbackQuery)
    assert isinstance(edit, EditMessageText)
    assert edit.text == MODE_PROMPT
    assert [row[0].callback_data for row in edit.reply_markup.inline_keyboard] == [
        "mode:expert",
        "mode:owner",
    ]
    assert pool.execute.await_args.args[1:] == (91234, None)

    assert update()[0].text == MODE_PROMPT
    assert update(prompt.text, "consent:decline")[1].text == MODE_PROMPT
    pool.execute.assert_awaited_once()


def test_decline_and_restart(chat):
    update, pool = chat
    pool.fetchrow.return_value = {"consent_at": None}
    (prompt,) = update()
    answer, edit = update(prompt.text, "consent:decline")
    assert isinstance(answer, AnswerCallbackQuery)
    assert edit.text == DECLINED and edit.reply_markup is None
    assert update()[0].text == prompt.text
    pool.execute.assert_not_awaited()


def test_registration_in_groups_is_ignored(chat):
    update, pool = chat
    assert update(chat_type="group") == []
    assert update(action="consent:accept", chat_type="group") == []
    pool.fetchrow.assert_not_awaited()
    pool.execute.assert_not_awaited()


def test_demo_callback_cannot_accept_changed_terms(chat, monkeypatch):
    update, pool = chat
    (demo,) = update()
    monkeypatch.delenv("TELEGRAM_CONSENT_DEMO")
    assert update()[0].reply_markup is None
    monkeypatch.setenv("CONSENT_URL", "https://example.test/consent")
    monkeypatch.setenv("PRIVACY_POLICY_URL", "https://example.test/privacy")
    (prompt,) = update()
    assert "https://example.test/consent" in prompt.text
    assert "https://example.test/privacy" in prompt.text
    assert update(demo.text, "consent:accept")[1].text != MODE_PROMPT
    pool.execute.assert_not_awaited()
    pool.fetchrow.return_value = {"consent_at": "accepted", "active_mode": None}
    assert update(prompt.text, "consent:accept")[1].text == MODE_PROMPT


def test_menu_and_switch_mode(chat):
    update, pool = chat
    for mode, label in (("expert", "Ищу проект"), ("owner", "Ищу экспертов")):
        pool.fetchrow.return_value = {"consent_at": "accepted", "active_mode": mode}
        answer, menu = update(action=f"mode:{mode}")
        assert isinstance(answer, AnswerCallbackQuery)
        assert pool.execute.await_args.args[1:] == (91234, mode)
        assert label in menu.text
        assert [row[0].callback_data for row in menu.reply_markup.inline_keyboard] == [
            "menu:unavailable",
            "menu:mode",
            "menu:help",
        ]
        assert update("/start")[0].text == update("/menu")[0].text == menu.text
        assert update(action="menu:mode")[1].text == MODE_PROMPT
        help_screen = update("/help")[0]
        assert update(action="menu:help")[1].text == help_screen.text
        assert (
            help_screen.reply_markup.inline_keyboard[0][0].callback_data == "menu:home"
        )
        assert update(action="menu:home")[1].text == menu.text
        assert update(action="menu:unavailable")[1].text == UNAVAILABLE


@pytest.mark.parametrize("command", ["/menu", "/help", "/profile", "/feed", "/matches"])
def test_commands_require_completed_registration(chat, command):
    update, pool = chat
    assert update(command)[0].text == update("/start")[0].text
    pool.fetchrow.return_value = {"consent_at": "accepted", "active_mode": None}
    assert update(command)[0].text == MODE_PROMPT


@pytest.mark.parametrize("section", ["profile", "feed", "matches"])
def test_web_app_destinations(chat, monkeypatch, section):
    update, pool = chat
    pool.fetchrow.return_value = {"consent_at": "accepted", "active_mode": "owner"}
    for url in ("", "http://example.test", "https://"):
        monkeypatch.setenv("MINI_APP_URL", url)
        assert update("/" + section)[0].text == UNAVAILABLE
        assert update("/menu")[0].reply_markup.inline_keyboard[0][0].web_app is None
    base = "https://example.test/app?lang=ru"
    monkeypatch.setenv("MINI_APP_URL", base)
    assert update("/menu")[0].reply_markup.inline_keyboard[0][0].web_app.url == base
    launch = update("/" + section)[0].reply_markup.inline_keyboard[0][0]
    assert launch.web_app.url == base + "&section=" + section
