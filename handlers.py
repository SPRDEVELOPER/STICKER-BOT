"""Telegram handlers: /addpack, /removepack and sticker enforcement."""
from __future__ import annotations

import asyncio
import html
import logging
import time
from typing import List, Tuple

from telegram import LinkPreviewOptions, Update
from telegram.constants import ChatMemberStatus, ChatType, ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from config import Config
from database import Database
from utils import format_pack_list, parse_pack_names, pack_line

log = logging.getLogger(__name__)

GROUP_TYPES = {ChatType.GROUP, ChatType.SUPERGROUP}
NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
MAX_PACKS_PER_COMMAND = 10
WARN_COOLDOWN_SECONDS = 600

USAGE_ADD = (
    "<b>Usage:</b> <code>/addpack https://t.me/addstickers/PackName</code>\n"
    "You can send several links at once, or reply to a sticker with /addpack."
)
USAGE_REMOVE = (
    "<b>Usage:</b> <code>/removepack https://t.me/addstickers/PackName</code>\n"
    "You can send several links at once, or reply to a sticker with /removepack."
)


# --------------------------------------------------------------------------- helpers
def _db(context: ContextTypes.DEFAULT_TYPE) -> Database:
    return context.application.bot_data["db"]


def _cfg(context: ContextTypes.DEFAULT_TYPE) -> Config:
    return context.application.bot_data["config"]


async def _reply(update: Update, text: str) -> None:
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.HTML, link_preview_options=NO_PREVIEW
    )


async def _is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """True for the group owner, administrators and anonymous admins."""
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if msg is None or chat is None:
        return False
    # Anonymous admins post "as the group" (sender_chat == the group itself).
    if msg.sender_chat is not None and msg.sender_chat.id == chat.id:
        return True
    if user is None:
        return False
    try:
        member = await context.bot.get_chat_member(chat.id, user.id)
    except TelegramError:
        log.exception("get_chat_member failed in chat %s", chat.id)
        return False
    return member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


async def _admin_gate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    chat = update.effective_chat
    if chat is None or chat.type not in GROUP_TYPES:
        await _reply(update, "This command only works inside a group. Add me to your group and make me an admin.")
        return False
    if not await _is_admin(update, context):
        await _reply(update, "⛔ Only the group owner and administrators can use this command.")
        return False
    return True


def _names_from_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> List[str]:
    names = parse_pack_names(" ".join(context.args or []))
    replied = update.effective_message.reply_to_message
    if replied and replied.sticker and replied.sticker.set_name:
        name = replied.sticker.set_name.lower()
        if name not in names:
            names.append(name)
    return names


# --------------------------------------------------------------------------- /addpack
async def addpack(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _admin_gate(update, context):
        return
    chat, user, db = update.effective_chat, update.effective_user, _db(context)

    names = _names_from_command(update, context)
    if not names:
        packs = await asyncio.to_thread(db.list_packs, chat.id)
        await _reply(update, f"{USAGE_ADD}\n\n{format_pack_list(packs)}")
        return

    overflow = names[MAX_PACKS_PER_COMMAND:]
    names = names[:MAX_PACKS_PER_COMMAND]

    added: List[Tuple[str, str]] = []
    existing: List[Tuple[str, str]] = []
    failed: List[Tuple[str, str]] = []

    for name in names:
        try:
            sticker_set = await context.bot.get_sticker_set(name)
        except BadRequest:
            failed.append((name, "pack not found"))
            continue
        except TelegramError:
            log.exception("get_sticker_set failed for %s", name)
            failed.append((name, "Telegram error, try again"))
            continue

        if str(getattr(sticker_set, "sticker_type", "")) == "custom_emoji":
            failed.append((name, "custom emoji packs can't be used as sticker packs"))
            continue

        is_new = await asyncio.to_thread(
            db.add_pack, chat.id, sticker_set.name, sticker_set.title, user.id if user else None
        )
        (added if is_new else existing).append((sticker_set.name.lower(), sticker_set.title))

    parts: List[str] = []
    if added:
        parts.append("✅ <b>Approved:</b>\n" + "\n".join(pack_line(n, t) for n, t in added))
    if existing:
        parts.append("ℹ️ <b>Already approved:</b>\n" + "\n".join(pack_line(n, t) for n, t in existing))
    if failed:
        parts.append(
            "❌ <b>Couldn't add:</b>\n"
            + "\n".join(f"• <code>{html.escape(n)}</code> – {html.escape(r)}" for n, r in failed)
        )
    if overflow:
        parts.append(f"⚠️ Only {MAX_PACKS_PER_COMMAND} packs are processed per command; "
                     f"{len(overflow)} skipped. Send them again.")
    await _reply(update, "\n\n".join(parts))


# --------------------------------------------------------------------------- /removepack
async def removepack(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _admin_gate(update, context):
        return
    chat, db = update.effective_chat, _db(context)

    names = _names_from_command(update, context)
    if not names:
        packs = await asyncio.to_thread(db.list_packs, chat.id)
        await _reply(update, f"{USAGE_REMOVE}\n\n{format_pack_list(packs)}")
        return

    removed: List[str] = []
    missing: List[str] = []
    for name in names[:MAX_PACKS_PER_COMMAND]:
        ok = await asyncio.to_thread(db.remove_pack, chat.id, name)
        (removed if ok else missing).append(name)

    parts: List[str] = []
    if removed:
        parts.append(
            "🗑 <b>Removed (stickers from these packs are now blocked):</b>\n"
            + "\n".join(f"• <code>{html.escape(n)}</code>" for n in removed)
        )
    if missing:
        parts.append(
            "ℹ️ <b>Not in the approved list:</b>\n"
            + "\n".join(f"• <code>{html.escape(n)}</code>" for n in missing)
        )
    await _reply(update, "\n\n".join(parts))


# --------------------------------------------------------------------------- enforcement
async def on_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg, chat = update.effective_message, update.effective_chat
    if msg is None or msg.sticker is None or chat is None or chat.type not in GROUP_TYPES:
        return

    cfg, db = _cfg(context), _db(context)
    set_name = msg.sticker.set_name  # None for stickers with no pack (e.g. detached/deleted sets)

    # Static, animated and video stickers all expose set_name the same way.
    if set_name and await asyncio.to_thread(db.is_approved, chat.id, set_name):
        return
    if cfg.allow_all_when_empty and await asyncio.to_thread(db.count_packs, chat.id) == 0:
        return
    if cfg.exempt_admins and await _is_admin(update, context):
        return

    try:
        await msg.delete()
    except TelegramError as exc:
        log.warning("Could not delete sticker in chat %s: %s", chat.id, exc)
        await _warn_missing_rights(chat.id, context)


async def _warn_missing_rights(chat_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Tell the group (at most once per cooldown) that the bot can't delete messages."""
    last = context.application.bot_data.setdefault("warned_at", {})
    now = time.monotonic()
    if now - last.get(chat_id, -WARN_COOLDOWN_SECONDS) < WARN_COOLDOWN_SECONDS:
        return
    last[chat_id] = now
    try:
        await context.bot.send_message(
            chat_id,
            "⚠️ I can't delete unauthorized stickers. Please make me an admin with the "
            "<b>Delete messages</b> permission.",
            parse_mode=ParseMode.HTML,
        )
    except TelegramError:
        pass


async def on_migrate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Group upgraded to supergroup: keep its whitelist."""
    msg = update.effective_message
    if msg and msg.migrate_to_chat_id:
        await asyncio.to_thread(_db(context).migrate_chat, msg.chat_id, msg.migrate_to_chat_id)
        log.info("Migrated whitelist %s -> %s", msg.chat_id, msg.migrate_to_chat_id)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Unhandled exception while processing update", exc_info=context.error)
