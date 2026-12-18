"""Sticker Pack Lock Bot - entry point."""
from __future__ import annotations

import logging

from dotenv import load_dotenv
from telegram import BotCommand, BotCommandScopeAllChatAdministrators
from telegram.ext import Application, CommandHandler, MessageHandler, filters

load_dotenv()

from config import Config  # noqa: E402  (after load_dotenv)
from database import Database  # noqa: E402
import handlers  # noqa: E402

log = logging.getLogger("stickerlock")


async def post_init(app: Application) -> None:
    me = await app.bot.get_me()
    log.info("Started as @%s (id=%s)", me.username, me.id)
    try:  # show the two commands only to group admins
        await app.bot.set_my_commands(
            [
                BotCommand("addpack", "Approve a sticker pack (link)"),
                BotCommand("removepack", "Remove an approved sticker pack"),
            ],
            scope=BotCommandScopeAllChatAdministrators(),
        )
    except Exception:  # cosmetic only
        log.warning("Could not set bot commands", exc_info=True)


async def post_shutdown(app: Application) -> None:
    app.bot_data["db"].close()
    log.info("Database closed. Bye.")


def main() -> None:
    config = Config.from_env()
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        level=getattr(logging, config.log_level, logging.INFO),
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if config.on_railway_without_volume:
        log.warning(
            "Running on Railway with NO volume attached: the SQLite file will be wiped on every "
            "redeploy. Attach a Volume (see README) to keep approved packs permanently."
        )
    log.info("Using database at %s", config.db_path)

    app = (
        Application.builder()
        .token(config.bot_token)
        .concurrent_updates(True)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    app.bot_data["config"] = config
    app.bot_data["db"] = Database(config.db_path)

    app.add_handler(CommandHandler("addpack", handlers.addpack))
    app.add_handler(CommandHandler("removepack", handlers.removepack))
    app.add_handler(MessageHandler(filters.Sticker.ALL & filters.ChatType.GROUPS, handlers.on_sticker))
    app.add_handler(MessageHandler(filters.StatusUpdate.MIGRATE, handlers.on_migrate))
    app.add_error_handler(handlers.on_error)

    # Only messages are needed; stale updates from downtime are dropped on boot.
    app.run_polling(allowed_updates=["message"], drop_pending_updates=True)


if __name__ == "__main__":
    main()
