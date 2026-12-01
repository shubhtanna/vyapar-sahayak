"""Phase 2.1 / 3 Telegram screens: 💼 मेरा खाता (plan, report, loan readiness, family) and JECP admin."""
from __future__ import annotations

import io
import re

from telegram import InlineKeyboardButton as IB, InlineKeyboardMarkup, InputFile, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from . import ledger, money

BTN_ACCOUNT = "💼 मेरा खाता"


def _db():
    from . import bot

    return bot.db


def _menu(ctx):
    from . import bot

    return bot.menu(ctx)


def uid(update: Update) -> int:
    """The business this Telegram user writes into (their own, or the shop they joined)."""
    return money.owner_of(_db(), update.effective_user.id)


def is_admin(update: Update) -> bool:
    return update.effective_user.id in money.admin_ids()


# ------------------------------------------------------------------ 💼 account
async def account_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    db = _db()
    u = uid(update)
    if not db.get_business(u):
        await update.message.reply_text("पहले /start से अपना व्यापार बताइए 🙏")
        return
    p = money.current_plan(db, u)
    plan = f"⭐ आपका प्लान: {p['name_hi']}" + (f" ({p['valid_until']} तक)" if p["valid_until"] else "")
    kb = InlineKeyboardMarkup([
        [IB("📊 हफ्ते का हिसाब-किताब", callback_data="acc:week"), IB("📄 व्यापार पासपोर्ट", callback_data="acc:report")],
        [IB("🏦 लोन की तैयारी", callback_data="acc:loan"), IB("⭐ प्लान", callback_data="acc:plan")],
        [IB("📤 CA के लिए महीने का हिसाब", callback_data="acc:ca"),
         IB("👨‍👩‍👧 परिवार/स्टाफ़ जोड़ें", callback_data="acc:family")]])
    await update.message.reply_text(f"💼 मेरा खाता\n{plan}", reply_markup=kb)


async def on_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    db = _db()
    u = uid(update)
    b = db.get_business(u)
    if not b:
        await q.message.reply_text("पहले /start से अपना व्यापार बताइए 🙏")
        return
    action = q.data.split(":", 1)[1]
    if action == "week":
        await q.message.reply_text(ledger.week_card_text(ledger.week_card(db, u)))
    elif action == "report":
        data = money.report_html(db, u)
        db.log(u, "report_downloaded", {})
        await q.message.reply_document(InputFile(io.BytesIO(data), filename="vyapar_passport.html"),
                                       caption="📄 आपका व्यापार पासपोर्ट — सिर्फ़ आपके दर्ज हिसाब से बना। "
                                               "फ़ोन में खोलें या प्रिंट करें। यह आपकी मर्ज़ी के बिना किसी को नहीं जाता।")
    elif action == "loan":
        h = money.health(db, u)
        checks = money.loan_readiness(h)
        lines = "\n".join(f"{'✅' if ok else '⬜'} {label} ({val})" for label, ok, val in checks)
        ready = all(ok for _, ok, _ in checks)
        consent = money.has_consent(db, u)
        text = (f"🏦 लोन की तैयारी\n\n{lines}\n\n" +
                ("🎉 आपका हिसाब लोन-पार्टनर को दिखाने लायक है।" if ready else
                 "रोज़ हिसाब लिखते रहिए — 90 दिन का साफ़ हिसाब बैंक/NBFC को भरोसा देता है।") +
                "\n\nआपकी अनुमति हो तो JECP आपकी रिपोर्ट अपने लोन-पार्टनर को दिखाएगा। "
                "अनुमति कभी भी वापस ले सकते हैं। हम लोन की गारंटी नहीं देते।")
        btn = (IB("🚫 अनुमति वापस लें", callback_data="cons:revoke") if consent else
               IB("✅ हाँ, JECP मेरी रिपोर्ट दिखा सकता है", callback_data="cons:give"))
        await q.message.reply_text(text, reply_markup=InlineKeyboardMarkup([[btn]]))
    elif action == "plan":
        p = money.current_plan(db, u)
        price = money.PLANS["plus"]["price"]
        kb = InlineKeyboardMarkup([[IB(f"1 महीना — ₹{price}", callback_data="pl:1"),
                                    IB(f"3 महीने — ₹{price * 3}", callback_data="pl:3")]])
        await q.message.reply_text(
            f"⭐ प्लान\n\nमुफ़्त (हमेशा): रोज़ {money.PLANS['free']['leads_per_day']} नए ग्राहक, पूरा हिसाब-किताब, "
            f"उधार याद दिलाना, व्यापार पासपोर्ट।\n\nप्लस ₹{price}/महीना: रोज़ {money.PLANS['plus']['leads_per_day']} "
            f"नए ग्राहक + सखी से प्राथमिकता में मदद।\n\nअभी: {p['name_hi']}"
            + (f" (मुफ़्त ट्रायल/प्लान {p['valid_until']} तक)" if p["valid_until"] else ""), reply_markup=kb)
    elif action == "ca":
        from datetime import datetime

        from .config import IST

        t = datetime.now(IST)
        data = money.ca_month_csv(db, u, t.year, t.month)
        db.log(u, "ca_export", {"month": f"{t.year}-{t.month:02d}"})
        await q.message.reply_document(
            InputFile(io.BytesIO(data), filename=f"hisaab_{t.year}_{t.month:02d}.csv"),
            caption="📤 इस महीने की बिक्री, ख़रीद और उधार — अपने CA को WhatsApp पर भेज दें। Excel में खुलती है।")
    elif action == "family":
        code = money.make_invite(db, u)
        mem = money.members(db, u)
        await q.message.reply_text(
            f"👨‍👩‍👧 परिवार या स्टाफ़ भी इसी दुकान का हिसाब लिख सकते हैं।\nउनसे इस बॉट में यह लिखवाएँ:\n\n"
            f"/join {code}\n\nअभी जुड़े लोग: {len(mem)}। कोड सिर्फ़ भरोसे वालों को दें।")


async def on_consent(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    db = _db()
    u = uid(update)
    if update.effective_user.id != u:
        await q.message.reply_text("यह अनुमति सिर्फ़ दुकान के मालिक दे सकते हैं।")
        return
    if q.data == "cons:give":
        money.give_consent(db, u)
        await q.edit_message_text("✅ अनुमति दर्ज। JECP आपकी रिपोर्ट अपने लोन-पार्टनर को दिखा सकता है। "
                                  "वापस लेने के लिए 💼 → 🏦 में जाएँ।")
    else:
        money.revoke_consent(db, u)
        await q.edit_message_text("🚫 अनुमति वापस ले ली गई। आपकी रिपोर्ट आगे किसी को नहीं दिखाई जाएगी।")


async def on_plan(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    months = int(q.data.split(":")[1])
    amount = money.PLANS["plus"]["price"] * months
    upi = money.payment_upi()
    if not upi:
        await q.message.reply_text("अभी ऑनलाइन भुगतान चालू नहीं है — अपनी सखी/JECP टीम से बात करें।")
        return
    ctx.user_data["await_utr"] = months
    await q.message.reply_text(
        f"₹{amount} इस UPI ID पर भेजें:\n{upi}\n\nभेजने के बाद UPI का 12 अंक का रेफ़रेंस नंबर (UTR) यहाँ लिखें। "
        "JECP टीम जाँचकर प्लस चालू कर देगी।")


async def route_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    if "await_utr" not in ctx.user_data:
        return False
    months = ctx.user_data.pop("await_utr")
    utr = re.sub(r"\D", "", text)
    if len(utr) < 8:
        await update.message.reply_text("रेफ़रेंस नंबर सही नहीं लगा। '💼 मेरा खाता' → '⭐ प्लान' से फिर कोशिश करें।",
                                        reply_markup=_menu(ctx))
        return True
    req = money.request_payment(_db(), uid(update), months, utr)
    await update.message.reply_text("🙏 धन्यवाद! जाँच के बाद प्लस चालू होते ही बताएँगे।", reply_markup=_menu(ctx))
    for a in money.admin_ids():
        try:
            await ctx.bot.send_message(a, f"💳 भुगतान #{req['id']}: user {req['user_id']}, ₹{req['amount']}, "
                                          f"UTR {utr}\n/approve {req['id']}   /reject {req['id']}")
        except Exception:
            pass
    return True


# ------------------------------------------------------------------ family / staff
async def join_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    db = _db()
    if not ctx.args:
        await update.message.reply_text("ऐसे लिखें: /join कोड")
        return
    if db.get_business(update.effective_user.id):
        await update.message.reply_text("आपका अपना व्यापार पहले से है। किसी और की दुकान से जुड़ने के लिए "
                                        "पहले ⚙️ प्रोफ़ाइल से अपना डेटा मिटाएँ।")
        return
    owner = money.join(db, update.effective_user.id, ctx.args[0])
    if not owner:
        await update.message.reply_text("यह कोड सही नहीं है या पुराना हो गया।")
        return
    b = db.get_business(owner)
    await update.message.reply_text(f"✅ आप '{b['biz_name']}' के हिसाब से जुड़ गए। अब आप जो लिखेंगे वह उसी दुकान में जाएगा।",
                                    reply_markup=_menu(ctx))
    try:
        await ctx.bot.send_message(b["chat_id"], f"👨‍👩‍👧 {update.effective_user.first_name} आपकी दुकान के हिसाब से जुड़ गए।")
    except Exception:
        pass


async def leave_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    money.leave(_db(), update.effective_user.id)
    await update.message.reply_text("आप उस दुकान के हिसाब से अलग हो गए। अपना व्यापार शुरू करने के लिए /start।")


# ------------------------------------------------------------------ JECP admin
async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return
    await update.message.reply_text(money.stats_text(money.admin_stats(_db())) +
                                     "\n\n/admin_export — 60-दिन टेस्ट की CSV\n/admin_reports — अनुमति वाली रिपोर्टें\n"
                                     "/payments — बाकी भुगतान")


async def admin_export(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return
    await update.message.reply_document(InputFile(io.BytesIO(money.export_csv(_db())), filename="pilot_export.csv"),
                                        caption="60-दिन टेस्ट: हर व्यापार की एक पंक्ति")


async def admin_reports(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return
    reps = money.consented_reports(_db())
    if not reps:
        await update.message.reply_text("अभी किसी ने रिपोर्ट दिखाने की अनुमति नहीं दी है।")
    for u, data in reps:
        await update.message.reply_document(InputFile(io.BytesIO(data), filename=f"passport_{u}.html"))
    _db().log(None, "admin_reports_exported", {"by": update.effective_user.id, "n": len(reps)})


async def payments_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        return
    pend = money.pending_payments(_db())
    txt = "\n".join(f"#{p['id']} user {p['user_id']} ₹{p['amount']} UTR {p['utr']} → /approve {p['id']}" for p in pend)
    await update.message.reply_text(txt or "कोई भुगतान बाकी नहीं।")


async def decide_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update) or not ctx.args or not ctx.args[0].isdigit():
        return
    approve = update.message.text.startswith("/approve")
    r = money.decide_payment(_db(), int(ctx.args[0]), update.effective_user.id, approve)
    if not r:
        await update.message.reply_text("यह भुगतान नहीं मिला या पहले ही तय हो चुका।")
        return
    await update.message.reply_text(f"#{r['id']} → {r['status']}")
    b = _db().get_business(r["user_id"])
    if b:
        p = money.current_plan(_db(), r["user_id"])
        msg = (f"⭐ प्लस चालू! {p['valid_until']} तक। अब रोज़ {p['leads_per_day']} नए ग्राहक।" if approve else
               "🙁 आपका भुगतान नहीं मिल पाया। सखी/JECP टीम से बात करें।")
        try:
            await ctx.bot.send_message(b["chat_id"], msg)
        except Exception:
            pass


def register(app: Application) -> None:
    app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_ACCOUNT)}$"), account_menu))
    app.add_handler(CallbackQueryHandler(on_account, pattern=r"^acc:"))
    app.add_handler(CallbackQueryHandler(on_consent, pattern=r"^cons:"))
    app.add_handler(CallbackQueryHandler(on_plan, pattern=r"^pl:"))
    register_admin(app)


def register_admin(app: Application) -> None:
    """Commands that work on either bot: family join/leave and JECP admin."""
    app.add_handler(CommandHandler("join", join_cmd))
    app.add_handler(CommandHandler("leave", leave_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("admin_export", admin_export))
    app.add_handler(CommandHandler("admin_reports", admin_reports))
    app.add_handler(CommandHandler("payments", payments_cmd))
    app.add_handler(CommandHandler(["approve", "reject"], decide_cmd))
