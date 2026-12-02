"""Phase 2 Telegram screens: रोज़ का हिसाब (stock, sales, udhaar) by text, voice or photo."""
from __future__ import annotations

import re

from telegram import InlineKeyboardButton as IB, InlineKeyboardMarkup, Update
from telegram.constants import ChatAction
from telegram.ext import Application, CallbackQueryHandler, ContextTypes, MessageHandler, filters

from . import ai, ledger, services, stt
from .bot_money import uid as owner_uid
from .config import IST
from .ledger import UNIT_HI, rupees

BTN_WRITE, BTN_BOOK = "📒 हिसाब लिखें", "📦 स्टॉक / उधार"

WRITE_HELP = (
    "📒 *आज का हिसाब बताइए* — आपकी डायरी जैसी है वैसी ही रहे:\n\n"
    "📸 *सबसे आसान: आज के डायरी के पन्ने की फ़ोटो भेज दीजिए* — हम पढ़ लेंगे\n"
    "🎙️ या *बोलकर* (voice note) · ⌨️ या *लिखकर*\n\n"
    "उदाहरण:\n• `आज 30 पैकेट हल्दी बनाया`\n• `12 डिब्बे टाइल्स बेचे छह हज़ार`\n"
    "• `रमेश को दो हज़ार उधार तीस दिन`\n• `सुरेश ने 500 वापस दिए`\n\n"
    "हम पढ़कर आपको दिखाएँगे — ✅ दबाने पर ही सेव होगा, ग़लत हो तो ↩️ से वापस।"
)


async def undo_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    n = ledger.undo(_db(), owner_uid(update))
    await update.message.reply_text("↩️ आख़िरी सेव किया हिसाब वापस ले लिया।" if n else "वापस लेने को कोई हिसाब नहीं है।",
                                    reply_markup=_menu(ctx))
OPENING_HELP = ("➕ अभी आपके पास कौन-सा माल कितना है? एक बार में सब बताइए (बोलकर, लिखकर या फ़ोटो):\n"
                "`हल्दी 40 पैकेट, मिर्च 25 पैकेट, धनिया 10 किलो`")


def _db():
    from . import bot

    return bot.db


def _menu(ctx):
    from . import bot

    return bot.menu(ctx)


# ------------------------------------------------------------------ entry -> confirm -> save
async def show_confirm(msg, ctx: ContextTypes.DEFAULT_TYPE, entries: list[dict], source: str,
                       uid: int | None = None) -> None:
    from . import insights

    ctx.user_data["pending_entries"] = {"entries": entries, "source": source}
    lines = "\n".join(f"{i}. {ledger.describe(e)}" for i, e in enumerate(entries, 1))
    # Udhaar guard: show the customer's payment habit BEFORE the credit is saved
    guard = []
    if uid is not None:
        for e in entries:
            if e.get("kind") == "udhaar_given" and e.get("party") and e.get("amount"):
                guard.append(insights.credit_check(_db(), uid, e["party"], int(e["amount"]),
                                                   int(e.get("days") or ledger.DEFAULT_CREDIT_DAYS))["note"])
    extra = ("\n\n" + "\n".join(guard)) if guard else ""
    kb = InlineKeyboardMarkup([[IB("✅ सब सही, सेव करें", callback_data="en:save"),
                                IB("❌ रद्द", callback_data="en:cancel")]])
    await msg.reply_text(f"मैंने यह समझा 👇\n\n{lines}{extra}\n\nकुछ ग़लत हो तो ❌ दबाकर फिर से बोलें/लिखें।",
                         reply_markup=kb)


async def handle_entry_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str, source: str = "text") -> bool:
    """Returns True if the text was a hisaab entry (handled)."""
    opening = ctx.user_data.get("mode") == "opening"
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    entries, reader = await services.read_entries(text, opening=opening)
    _db().log(owner_uid(update), "hisaab_read", {"source": source, "reader": reader, "n": len(entries)})
    if not entries:
        return False
    await show_confirm(update.message, ctx, entries, source, uid=owner_uid(update))
    return True


async def on_entry_action(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    if q.data.startswith("en:undo:"):
        n = ledger.undo(_db(), owner_uid(update), q.data.split(":", 2)[2])
        await q.edit_message_text("↩️ यह हिसाब वापस ले लिया गया — स्टॉक और उधार पहले जैसे हो गए।" if n else
                                  "यह हिसाब पहले ही वापस लिया जा चुका है।")
        return
    pending = ctx.user_data.pop("pending_entries", None)
    if not pending:
        await q.edit_message_text("यह हिसाब पहले ही सेव या रद्द हो चुका है।")
        return
    if q.data == "en:cancel":
        await q.edit_message_text("❌ रद्द किया। फिर से बोलिए या लिखिए।")
        return
    uid = owner_uid(update)
    batch = ledger.new_batch()
    warnings = ledger.apply(_db(), uid, pending["entries"], pending["source"], batch=batch)
    ctx.user_data.pop("mode", None)
    n, amt = ledger.today_sales(_db(), uid)
    lines = "\n".join(ledger.describe(e) for e in pending["entries"])
    extra = ("\n\n" + "\n".join(warnings)) if warnings else ""
    await q.edit_message_text(f"✅ सेव हो गया!\n\n{lines}{extra}\n\nआज की बिक्री: {n} एंट्री · {rupees(amt)}",
                              reply_markup=InlineKeyboardMarkup([[IB("↩️ ग़लत है, वापस लें",
                                                                     callback_data=f"en:undo:{batch}")]]))
    alerts = ledger.restock_alerts(_db(), uid)
    if alerts:
        a = alerts[0]
        await q.message.reply_text(f"⚠️ {a['name']} ~{a['days_left']:g} दिन में ख़त्म हो सकता है। "
                                   f"{a['suggest']} {UNIT_HI.get(a['unit'], a['unit'])} बनाइए/मँगाइए।",
                                   reply_markup=restock_keyboard(a, uid) or _menu(ctx))


def restock_keyboard(a: dict, uid: int) -> InlineKeyboardMarkup | None:
    """Phase 2.1: one tap opens a ready order to this item's supplier (the owner sends it)."""
    if not a.get("supplier_phone"):
        return None
    b = _db().get_business(uid) or {}
    text = ledger.supplier_order_text(b.get("biz_name") or "", a["name"], a["suggest"], a["unit"])
    wa = services.whatsapp_link(a["supplier_phone"], text)
    return InlineKeyboardMarkup([[IB(f"📲 {a['supplier']} को ऑर्डर भेजें", url=wa)]]) if wa else None


# ------------------------------------------------------------------ menu screens
async def write_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    ctx.user_data["mode"] = "entry"
    await update.message.reply_text(WRITE_HELP, parse_mode="Markdown")


async def book_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    kb = InlineKeyboardMarkup([
        [IB("📦 मेरा स्टॉक", callback_data="hb:stock"), IB("💰 किससे पैसे लेने हैं", callback_data="hb:recv")],
        [IB("📝 मुझे किसे देने हैं", callback_data="hb:pay"), IB("➕ अभी का स्टॉक बताएँ", callback_data="hb:open")],
        [IB("👥 ग्राहक कुंडली", callback_data="hb:cust"), IB("🏭 सप्लायर / समय", callback_data="hb:sup")],
        [IB("💳 मेरी UPI ID", callback_data="hb:upi")]])
    await update.message.reply_text("📦 स्टॉक और उधार — क्या देखना है?", reply_markup=kb)


def party_keyboard(r: dict, biz_name: str, upi: str | None) -> InlineKeyboardMarkup:
    rows = []
    wa = services.whatsapp_link(r.get("phone"), ledger.reminder_text(biz_name, r["name"], r["due"], upi)) \
        if r.get("phone") else None
    if wa:
        rows.append([IB("📲 याद दिलाएँ (WhatsApp, आप भेजें)", url=wa)])
    else:
        rows.append([IB("📞 इनका मोबाइल नंबर जोड़ें", callback_data=f"ud:{r['party_id']}:phone")])
    rows.append([IB(f"✅ पूरे {rupees(r['due'])} मिले", callback_data=f"ud:{r['party_id']}:full"),
                 IB("✍️ कुछ मिले", callback_data=f"ud:{r['party_id']}:part")])
    rows.append([IB("⏰ 7 दिन बाद याद दिलाएँ", callback_data=f"ud:{r['party_id']}:snooze")])
    return InlineKeyboardMarkup(rows)


def party_card(r: dict) -> str:
    if r["days_overdue"] > 0:
        when = f"⏰ {r['days_overdue']} दिन ऊपर हो गए"
    elif r["days_overdue"] == 0:
        when = "📅 आज लेना है"
    else:
        when = f"📅 {-r['days_overdue']} दिन बाद"
    return f"👤 {r['name']}\n💰 {rupees(r['due'])} बाकी · {r['age_days']} दिन से\n{when}" + \
        (f"\n📞 {r['phone']}" if r.get("phone") else "")


async def on_book_action(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    uid = owner_uid(update)
    db = _db()
    action = q.data.split(":")[1]
    if action == "stock":
        items = ledger.stock_list(db, uid)
        if not items:
            await q.message.reply_text("अभी कोई माल दर्ज नहीं है। '➕ अभी का स्टॉक बताएँ' दबाइए।")
            return
        alerts = {a["id"]: a for a in ledger.restock_alerts(db, uid)}
        lines = []
        for it in items:
            unit = UNIT_HI.get(it["unit"], it["unit"])
            a = alerts.get(it["id"])
            tail = f"  ⚠️ ~{a['days_left']:g} दिन · {a['suggest']} {unit} बनाइए" if a else ""
            lines.append(f"• {it['name']}: {it['stock']:g} {unit}{tail}")
        await q.message.reply_text("📦 आपका स्टॉक\n" + "\n".join(lines))
    elif action == "recv":
        recv = ledger.receivables(db, uid)
        if not recv:
            await q.message.reply_text("🎉 अभी किसी पर आपका उधार बाकी नहीं है।")
            return
        ag = ledger.ageing(recv)
        await q.message.reply_text(
            f"💰 बाज़ार में कुल उधार: {rupees(sum(r['due'] for r in recv))}\n"
            f"0-15 दिन: {rupees(ag['0-15'])} · 16-30 दिन: {rupees(ag['16-30'])} · 30+ दिन: {rupees(ag['30+'])}")
        b = db.get_business(uid) or {}
        upi = (b.get("profile") or {}).get("upi_id")
        for r in recv[:10]:
            await q.message.reply_text(party_card(r), reply_markup=party_keyboard(r, b.get("biz_name") or "", upi))
    elif action == "pay":
        pay = ledger.payables(db, uid)
        txt = "\n".join(f"• {p['name']}: {rupees(p['due'])} (तारीख़ {p['due_on']})" for p in pay)
        await q.message.reply_text("📝 आपको इन्हें देना है\n" + txt if pay else "आप पर अभी कोई उधार दर्ज नहीं है।")
    elif action == "open":
        ctx.user_data["mode"] = "opening"
        await q.message.reply_text(OPENING_HELP, parse_mode="Markdown")
    elif action == "sup":
        items = ledger.stock_list(db, uid)
        if not items:
            await q.message.reply_text("पहले '➕ अभी का स्टॉक बताएँ' से अपना माल जोड़ें।")
            return
        btns = [IB(it["name"], callback_data=f"sup:{it['id']}") for it in items[:20]]
        await q.message.reply_text("किस माल का सप्लायर / बनाने में लगने वाला समय बताना है?",
                                   reply_markup=InlineKeyboardMarkup([btns[i:i + 3] for i in range(0, len(btns), 3)]))
    elif action == "upi":
        ctx.user_data["mode"] = "upi"
        await q.message.reply_text("अपनी UPI ID लिखें (जैसे shyam@okicici)। याद दिलाने वाले मैसेज में जुड़ जाएगी।")


async def on_udhaar_action(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    uid = owner_uid(update)
    db = _db()
    _, pid, action = q.data.split(":")
    pid = int(pid)
    recv = {r["party_id"]: r for r in ledger.receivables(db, uid)}
    r = recv.get(pid)
    if action == "phone":
        ctx.user_data["await_phone"] = pid
        await q.message.reply_text("इनका 10 अंक का मोबाइल नंबर लिखें:")
        return
    if not r:
        await q.edit_message_text("इनका कोई उधार बाकी नहीं है ✅")
        return
    if action == "full":
        ledger.settle(db, uid, pid, r["due"])
        db._conn.commit()
        db.log(uid, "udhaar_received", {"party": pid, "amount": r["due"]})
        await q.edit_message_text(f"✅ {r['name']} से {rupees(r['due'])} मिल गए। हिसाब साफ़!")
    elif action == "part":
        ctx.user_data["await_paid"] = pid
        await q.message.reply_text(f"{r['name']} से कितने रुपये मिले? सिर्फ़ नंबर लिखें:")
    elif action == "snooze":
        ledger.snooze(db, uid, pid, 7)
        await q.edit_message_text(party_card(r) + "\n\n⏰ 7 दिन बाद फिर याद दिलाएँगे।")


# ------------------------------------------------------------------ routing hooks used by bot.py
async def route_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    """Handle Phase 2 text. Returns True if handled."""
    from . import entries as rules
    from .leads import normalize_phone

    uid = owner_uid(update)
    db = _db()
    if ctx.user_data.get("await_paid"):
        pid = ctx.user_data.pop("await_paid")
        m = re.search(r"\d[\d,]*", text)
        if m:
            amt = int(m.group().replace(",", ""))
            left = ledger.settle(db, uid, pid, amt)
            db._conn.commit()
            db.log(uid, "udhaar_received", {"party": pid, "amount": amt - left})
            await update.message.reply_text(f"✅ {rupees(amt - left)} दर्ज किए।", reply_markup=_menu(ctx))
        return True
    if ctx.user_data.get("await_supplier"):
        item_id = ctx.user_data.pop("await_supplier")
        pm = re.search(r"(?:\+?91[\s-]?)?0?[6-9]\d{4}[\s-]?\d{5}", text)
        phone = normalize_phone(pm.group()) if pm else None
        m = re.search(r"(\d+)\s*(?:दिन|din|days?)", text, re.I)
        days = int(m.group(1)) if m else None
        name = re.sub(r"(?:\+?91[\s-]?)?0?[6-9]\d{4}[\s-]?\d{5}|\d+\s*(?:दिन|din|days?)", " ", text, flags=re.I)
        name = " ".join(name.replace(",", " ").split()) or None
        if name in ("खुद", "khud", "self", "मैं", "main"):
            name = None
        it = ledger.set_supplier(db, uid, item_id, name, phone, days)
        if it:
            await update.message.reply_text(
                f"✅ {it['name']}: " + (f"सप्लायर {name}" + (f" ({phone})" if phone else "") + " · " if name else "") +
                f"बनाने/आने में {it['lead_days']} दिन। अब माल ख़त्म होने से पहले बताएँगे"
                + (" और ऑर्डर का मैसेज तैयार देंगे।" if phone else "।"), reply_markup=_menu(ctx))
        return True
    if ctx.user_data.get("await_phone"):
        pid = ctx.user_data.pop("await_phone")
        phone = normalize_phone(text)
        if phone:
            with db.tx() as c:
                c.execute("UPDATE parties SET phone=? WHERE id=? AND user_id=?", (phone, pid, uid))
            await update.message.reply_text("📞 नंबर जुड़ गया। '📦 स्टॉक / उधार' → '💰 किससे पैसे लेने हैं' से "
                                            "याद दिलाइए।", reply_markup=_menu(ctx))
        else:
            await update.message.reply_text("नंबर सही नहीं लगा।", reply_markup=_menu(ctx))
        return True
    mode = ctx.user_data.get("mode")
    if mode == "upi":
        ctx.user_data.pop("mode")
        upi = text.strip()
        if re.fullmatch(r"[\w.\-]{2,}@[a-zA-Z]{2,}", upi):
            b = db.get_business(uid)
            b["profile"]["upi_id"] = upi
            db.save_business(uid, b["chat_id"], b)
            await update.message.reply_text(f"✅ UPI ID {upi} जुड़ गई।", reply_markup=_menu(ctx))
        else:
            await update.message.reply_text("यह UPI ID सही नहीं लगी (जैसे name@okicici)।", reply_markup=_menu(ctx))
        return True
    if mode in ("entry", "opening") or rules.looks_like_entry(text):
        handled = await handle_entry_text(update, ctx, text)
        if not handled and mode in ("entry", "opening"):
            ctx.user_data.pop("mode", None)  # don't trap the owner in entry mode
            await update.message.reply_text("🙁 इसमें हिसाब समझ नहीं आया। उदाहरण: `रमेश को 2000 उधार 30 दिन`",
                                            parse_mode="Markdown")
            return True
        return handled
    return False


async def process_ledger_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE, b64: str) -> None:
    if not ai.settings.ai_enabled:
        await update.effective_message.reply_text("फ़ोटो से हिसाब पढ़ने की सुविधा अभी बंद है — बोलकर या लिखकर बताइए।")
        return
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    got = await ai.read_ledger_image(b64)
    entries = ledger.clean_entries(got or [])
    if ctx.user_data.get("mode") == "opening":
        for e in entries:
            if e["kind"] in ("stock_in",):
                e["kind"] = "opening_stock"
    _db().log(owner_uid(update), "hisaab_read", {"source": "photo", "n": len(entries)})
    if not entries:
        await update.effective_message.reply_text("🙁 फ़ोटो से साफ़ हिसाब नहीं पढ़ पाए। रोशनी में सीधी फ़ोटो भेजें, "
                                                  "या बोलकर बताइए।")
        return
    await show_confirm(update.effective_message, ctx, entries, "photo", uid=owner_uid(update))


async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    from . import bot

    if not _db().get_business(owner_uid(update)):
        await update.message.reply_text("पहले /start से अपना व्यापार बताइए 🙏")
        return
    if not stt.enabled():
        await update.message.reply_text("🎙️ आवाज़ समझने की सुविधा अभी चालू नहीं है — कृपया लिखकर भेजें।",
                                        reply_markup=_menu(ctx))
        return
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    voice = update.message.voice or update.message.audio
    f = await voice.get_file()
    text = await stt.transcribe(bytes(await f.download_as_bytearray()))
    if not text:
        await update.message.reply_text("🙁 आवाज़ साफ़ नहीं सुनाई दी। फिर से धीरे बोलिए या लिखकर भेजिए।")
        return
    await update.message.reply_text(f"🎙️ सुना: “{text}”")
    if ctx.user_data.get("mode") != "opening":
        ctx.user_data["mode"] = "entry"
    if not await handle_entry_text(update, ctx, text, source="voice"):
        ctx.user_data.pop("mode", None)
        await update.message.reply_text(await ai.advise(_db().get_business(owner_uid(update)), text),
                                        reply_markup=bot.menu(ctx))


# ------------------------------------------------------------------ daily jobs
async def evening_hisaab_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    db = _db()
    for b in db.active_businesses():
        if not ledger.has_ledger(db, b["user_id"]):
            continue
        n, amt = ledger.today_sales(db, b["user_id"])
        done = f"आज अब तक {n} बिक्री दर्ज ({rupees(amt)})। " if n else ""
        try:
            await ctx.bot.send_message(b["chat_id"], f"🌙 {done}आज का बाकी हिसाब बताइए — एक voice note काफ़ी है 🎙️\n"
                                                     "(क्या बना, क्या बिका, किसे उधार दिया, किसने पैसे लौटाए)")
        except Exception:
            pass


async def morning_ledger(ctx: ContextTypes.DEFAULT_TYPE, b: dict) -> None:
    report = ledger.morning_report(_db(), b["user_id"])
    if report:
        await ctx.bot.send_message(b["chat_id"], "☀️ सुबह का हिसाब\n\n" + report, parse_mode="Markdown")
        for a in ledger.restock_alerts(_db(), b["user_id"])[:3]:
            kb = restock_keyboard(a, b["user_id"])
            if kb:
                await ctx.bot.send_message(b["chat_id"], f"🏭 {a['name']} के लिए:", reply_markup=kb)


async def on_supplier_pick(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    ctx.user_data["await_supplier"] = int(q.data.split(":")[1])
    await q.message.reply_text("सप्लायर का नाम, मोबाइल नंबर और माल आने/बनने में कितने दिन लगते हैं — लिखें:\n"
                               "`शर्मा ट्रेडर्स 9415012345 3 दिन`\nखुद बनाते हैं तो: `खुद 2 दिन`",
                               parse_mode="Markdown")


def register(app: Application) -> None:
    from datetime import time

    from .config import settings

    from telegram.ext import CommandHandler

    app.add_handler(CommandHandler("undo", undo_cmd))
    app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_WRITE)}$"), write_menu))
    app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_BOOK)}$"), book_menu))
    app.add_handler(CallbackQueryHandler(on_entry_action, pattern=r"^en:"))
    app.add_handler(CallbackQueryHandler(on_book_action, pattern=r"^hb:"))
    app.add_handler(CallbackQueryHandler(on_udhaar_action, pattern=r"^ud:"))
    app.add_handler(CallbackQueryHandler(on_supplier_pick, pattern=r"^sup:"))
    app.job_queue.run_daily(evening_hisaab_job, time=time(settings.hisaab_hour, 0, tzinfo=IST), name="hisaab")
