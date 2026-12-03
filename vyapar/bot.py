"""Telegram front end. Everything the owner sees is Hindi, buttons first, typing optional."""
from __future__ import annotations

import logging
import re
from datetime import datetime, time, timedelta

from telegram import (InlineKeyboardButton as IB, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup,
                      ReplyKeyboardRemove, Update)
from telegram.constants import ChatAction
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler,
                          MessageHandler, filters)

from . import ai, bot_hisaab, bot_money, bot_plan, ledger, money, services
from .bot_money import uid as owner_uid
from .catalog import BUSINESS_TYPES, BUYERS
from .config import IST, settings
from .db import DB

log = logging.getLogger(__name__)
db = DB()

(CONSENT, NAME, BTYPE, PRODUCTS, LOCATION, BUYERS_SEL, RADIUS, CAPACITY, OWNER, AREA) = range(10)

BTN_LEADS, BTN_MY, BTN_POST, BTN_STATS, BTN_ONLINE, BTN_PROFILE, BTN_ADD = (
    "🔍 नए ग्राहक", "📋 मेरे ग्राहक", "✍️ पोस्ट / लिस्टिंग", "📈 मेरी प्रगति", "🌐 ऑनलाइन दिखें", "⚙️ प्रोफ़ाइल",
    "📸 दुकान जोड़ें")
MENU = ReplyKeyboardMarkup([[bot_plan.BTN_PLAN], [BTN_LEADS, BTN_MY], [bot_hisaab.BTN_WRITE, bot_hisaab.BTN_BOOK],
                           [BTN_ADD, BTN_POST], [BTN_STATS, BTN_ONLINE], [bot_money.BTN_ACCOUNT, BTN_PROFILE]],
                           resize_keyboard=True)
# Two-bot setup: Phase 1 bot = new buyers; Phase 2 bot = hisaab + 💼 account (Phase 2.1 / 3)
MENU_P1 = ReplyKeyboardMarkup([[bot_plan.BTN_PLAN], [BTN_LEADS, BTN_MY], [BTN_ADD, BTN_POST], [BTN_STATS, BTN_ONLINE],
                               [BTN_PROFILE]], resize_keyboard=True)
MENU_P2 = ReplyKeyboardMarkup([[bot_plan.BTN_PLAN], [bot_hisaab.BTN_WRITE, bot_hisaab.BTN_BOOK],
                               [bot_money.BTN_ACCOUNT, BTN_PROFILE]], resize_keyboard=True)
MENUS = {"1": MENU_P1, "2": MENU_P2, "all": MENU}


def phase(ctx) -> str:
    """'1', '2' or 'all' — which bot this update arrived on."""
    return ctx.application.bot_data.get("phase", "all")


def has(ctx, p: str) -> bool:
    return phase(ctx) in (p, "all")


def menu(ctx) -> ReplyKeyboardMarkup:
    return MENUS[phase(ctx)]
LOC_KB = ReplyKeyboardMarkup([[KeyboardButton("📍 मैं इसी दुकान पर हूँ — लोकेशन भेजें", request_location=True)],
                              ["⏭️ लोकेशन छोड़ें"]], resize_keyboard=True, one_time_keyboard=True)

CONSENT_TEXT = (
    "🙏 नमस्ते! मैं *व्यापार सहायक* हूँ — Jagriti (JECP) का डिजिटल साथी।\n\n"
    "मैं आपके व्यापार को समझकर हर दिन आपके आसपास के *नए ग्राहक* (दुकानें, ढाबे, होटल) ढूँढूँगा "
    "और उनसे बात करने का मैसेज लिखकर दूँगा। मैसेज आप खुद अपने फ़ोन से भेजेंगे।\n\n"
    "🔒 आपकी जानकारी सिर्फ़ यह सेवा देने के लिए रखी जाएगी, किसी को बेची नहीं जाएगी। "
    "कभी भी /delete लिखकर सब मिटा सकते हैं।\n\nक्या शुरू करें? (2 मिनट लगेंगे)"
)
CONSENT_TEXT_P2 = (
    "🙏 नमस्ते! मैं *व्यापार सहायक — हिसाब* हूँ, Jagriti (JECP) का डिजिटल साथी।\n\n"
    "आप बोलकर, लिखकर या फ़ोटो से रोज़ का हिसाब बताइए — मैं स्टॉक, बिक्री और उधार संभालूँगा, "
    "बताऊँगा कि कौन-सा माल ख़त्म होने वाला है और किससे पैसे लेने हैं।\n\n"
    "🔒 आपकी जानकारी सिर्फ़ यह सेवा देने के लिए रखी जाएगी, किसी को बेची नहीं जाएगी। "
    "कभी भी /delete लिखकर सब मिटा सकते हैं।\n\nबस 4 छोटे सवाल (1 मिनट) — शुरू करें?"
)


def other_bot_hint(ctx) -> str:
    """Point owners to the other bot (usernames from .env, optional)."""
    import os

    if phase(ctx) == "1" and os.getenv("PHASE2_BOT_USERNAME"):
        return f"\n\n📒 रोज़ का हिसाब, स्टॉक और उधार के लिए: @{os.getenv('PHASE2_BOT_USERNAME').lstrip('@')}"
    if phase(ctx) == "2" and os.getenv("PHASE1_BOT_USERNAME"):
        return f"\n\n🔍 नए ग्राहक ढूँढने के लिए: @{os.getenv('PHASE1_BOT_USERNAME').lstrip('@')}"
    return ""


# Which questions each sign-up path asks. The Hisaab bot never asks about buyers, delivery radius or capacity.
FLOWS = {"p1": ["name", "btype", "products", "location", "buyers", "radius"],
         "p2": ["name", "btype", "owner", "area"],
         "resume": ["products", "location", "buyers", "radius"]}  # Hisaab user opening the Grahak bot


def _step(ctx, key: str) -> str:
    order = FLOWS[ctx.user_data.get("onb", {}).get("flow", "p1")]
    return f"{order.index(key) + 1}/{len(order)} · " if key in order else ""


def _grid(buttons: list[IB], per_row: int = 2) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([buttons[i:i + per_row] for i in range(0, len(buttons), per_row)])


# ============================================================ onboarding
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    redo = bool(update.callback_query)  # "✏️ फिर से बताएँ" from the profile
    if update.callback_query:
        await update.callback_query.answer()
    ctx.user_data.clear()
    if not redo and owner_uid(update) == update.effective_user.id and db.get_business(owner_uid(update)):
        # Already registered (possibly through the other bot): no need to onboard again
        b = db.get_business(owner_uid(update))
        if phase(ctx) == "1" and services.needs_buyer_setup(b):
            keep = ("biz_name", "btype", "products", "consent_at", "owner_gender", "area_type", "referred_by", "town")
            ctx.user_data["onb"] = {**{k: b.get(k) for k in keep}, "flow": "resume",
                                    "buyer_types": list(BUSINESS_TYPES.get(b.get("btype") or "other",
                                                                           BUSINESS_TYPES["other"]).buyers)}
            await update.effective_message.reply_text(
                f"🙏 {b['biz_name']} — आपका व्यापार हिसाब वाले बॉट से पहले से जुड़ा है।\n"
                "नए ग्राहक ढूँढने के लिए बस 4 छोटे सवाल और।")
            return await _ask_products(update.effective_message, ctx)
        hello = ("📒 नमस्ते! बोलकर, लिखकर या फ़ोटो से आज का हिसाब बताइए।" if phase(ctx) == "2"
                 else "🔍 नमस्ते! '🔍 नए ग्राहक' दबाइए।")
        await update.effective_message.reply_text(f"🙏 {b['biz_name']} — आपका स्वागत है।\n{hello}{other_bot_hint(ctx)}",
                                                  reply_markup=menu(ctx))
        return ConversationHandler.END
    if owner_uid(update) != update.effective_user.id:  # this person writes into someone else's shop
        await update.effective_message.reply_text("आप किसी दुकान के हिसाब से जुड़े हैं — मेनू से काम करें। "
                                                  "अपना अलग व्यापार शुरू करना हो तो पहले /leave लिखें।",
                                                  reply_markup=menu(ctx))
        return ConversationHandler.END
    # Deep link from a Sakhi/JECP poster: t.me/<bot>?start=sakhi_<code>
    if ctx.args:
        ctx.user_data["ref"] = re.sub(r"[^\w-]", "", ctx.args[0])[:40]
    db.log(owner_uid(update), "start", {"ref": ctx.user_data.get("ref")})
    await update.effective_message.reply_text(
        CONSENT_TEXT_P2 if phase(ctx) == "2" else CONSENT_TEXT, parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[IB("✅ हाँ, शुरू करें", callback_data="consent:yes"),
                                            IB("❌ अभी नहीं", callback_data="consent:no")]]))
    return CONSENT


async def on_consent(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data.endswith("no"):
        await q.edit_message_text("ठीक है 🙏 जब चाहें /start लिखकर शुरू करें।")
        return ConversationHandler.END
    ctx.user_data["onb"] = {"consent_at": datetime.now(IST).isoformat(timespec="seconds"),
                            "referred_by": ctx.user_data.get("ref"), "flow": "p2" if phase(ctx) == "2" else "p1"}
    await q.edit_message_text(f"{_step(ctx, 'name')}आपके व्यापार / दुकान / यूनिट का नाम क्या है?\n(जैसे: श्याम मसाला उद्योग)")
    return NAME


async def on_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    ctx.user_data["onb"]["biz_name"] = update.message.text.strip()[:80]
    btns = [IB(t.hi, callback_data=f"bt:{t.id}") for t in BUSINESS_TYPES.values()]
    await update.message.reply_text(f"{_step(ctx, 'btype')}आप क्या काम करते हैं? एक चुनें 👇", reply_markup=_grid(btns))
    return BTYPE


async def on_btype(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    bt = BUSINESS_TYPES[q.data.split(":", 1)[1]]
    ctx.user_data["onb"]["btype"] = bt.id
    ctx.user_data["onb"]["buyer_types"] = list(bt.buyers)
    if ctx.user_data["onb"].get("flow") == "p2":  # Hisaab bot: no products/location/buyer questions
        await q.edit_message_text(f"✔️ {bt.hi}")
        return await _ask_owner(q.message, ctx)
    return await _ask_products(q.message, ctx, edit=q, prefix=f"✔️ {bt.hi}\n\n")


async def _ask_products(msg, ctx, edit=None, prefix: str = "") -> int:
    bt = BUSINESS_TYPES.get(ctx.user_data["onb"].get("btype") or "other", BUSINESS_TYPES["other"])
    ex = f"\n(जैसे: {bt.example_products})" if bt.example_products else ""
    text = f"{prefix}{_step(ctx, 'products')}आप कौन-कौन सा माल बनाते / बेचते हैं? लिखकर भेजें।{ex}"
    kb = InlineKeyboardMarkup([[IB("⏭️ छोड़ें", callback_data="prod:skip")]])
    await (edit.edit_message_text(text, reply_markup=kb) if edit else msg.reply_text(text, reply_markup=kb))
    return PRODUCTS


async def _ask_location(msg, ctx) -> int:
    kb = ReplyKeyboardMarkup([[KeyboardButton("📍 मेरी लोकेशन भेजें", request_location=True)]],
                             resize_keyboard=True, one_time_keyboard=True)
    await msg.reply_text(f"{_step(ctx, 'location')}आपका काम कहाँ है?\nदुकान/यूनिट पर हों तो नीचे 📍 बटन दबाएँ, "
                         "नहीं तो कस्बे/गाँव का नाम लिखें (जैसे: देवरिया, सलेमपुर)।", reply_markup=kb)
    return LOCATION


async def on_products(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("ठीक है, बाद में बता दीजिएगा।")
        return await _ask_location(update.callback_query.message, ctx)
    ctx.user_data["onb"]["products"] = update.message.text.strip()[:300]
    return await _ask_location(update.message, ctx)


def _buyers_kb(selected: list[str]) -> InlineKeyboardMarkup:
    btns = [IB(("✅ " if b.id in selected else "▫️ ") + b.hi, callback_data=f"by:{b.id}") for b in BUYERS.values()]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)] + [[IB("➡️ आगे बढ़ें", callback_data="by:done")]]
    return InlineKeyboardMarkup(rows)


async def on_location(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    onb = ctx.user_data["onb"]
    if update.message.location:
        onb["lat"], onb["lon"] = update.message.location.latitude, update.message.location.longitude
        await update.message.reply_text("📍 लोकेशन मिल गई।", reply_markup=ReplyKeyboardRemove())
    else:
        onb["town"] = update.message.text.strip()[:60]
        await update.message.reply_text(f"✔️ {onb['town']}", reply_markup=ReplyKeyboardRemove())
    await update.message.reply_text(
        f"{_step(ctx, 'buyers')}आपका माल कौन खरीदता है / खरीद सकता है? जितने सही हों सब चुनें, फिर 'आगे बढ़ें' दबाएँ।",
        reply_markup=_buyers_kb(onb["buyer_types"]))
    return BUYERS_SEL


async def on_buyer_toggle(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    onb = ctx.user_data["onb"]
    choice = q.data.split(":", 1)[1]
    if choice == "done" and not onb["buyer_types"]:
        await q.answer("कम से कम एक चुनें", show_alert=True)
        return BUYERS_SEL
    await q.answer()
    if choice == "done":
        btns = [IB(f"{k} किमी", callback_data=f"rad:{k}") for k in (5, 10, 25, 50)]
        await q.edit_message_text(f"{_step(ctx, 'radius')}आप कितनी दूर तक माल पहुँचा सकते हैं?", reply_markup=_grid(btns, 4))
        return RADIUS
    sel = onb["buyer_types"]
    sel.remove(choice) if choice in sel else sel.append(choice)
    await q.edit_message_reply_markup(_buyers_kb(sel))
    return BUYERS_SEL


async def on_radius(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    ctx.user_data["onb"]["radius_km"] = int(q.data.split(":")[1])
    await q.edit_message_text(
        "आख़िरी सवाल: अगर नए ऑर्डर आएँ तो क्या आप अगले 2 हफ्ते में ज़्यादा माल बना / ला सकते हैं?",
        reply_markup=InlineKeyboardMarkup([[IB("हाँ, दुगना तक", callback_data="cap:double")],
                                           [IB("थोड़ा और", callback_data="cap:some")],
                                           [IB("अभी नहीं", callback_data="cap:none")]]))
    return CAPACITY


async def on_capacity(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    ctx.user_data["onb"]["capacity"] = q.data.split(":")[1]
    if ctx.user_data["onb"].get("flow") == "resume":  # owner/area were answered in the Hisaab bot
        return await _finish_grahak(update, ctx)
    await q.edit_message_text("दो छोटे सवाल और (इससे JECP महिलाओं और गाँव के व्यापार की बेहतर मदद कर पाता है)।")
    return await _ask_owner(q.message, ctx)


async def _ask_owner(msg, ctx) -> int:
    await msg.reply_text(f"{_step(ctx, 'owner')}काम कौन चलाता है?",
                         reply_markup=InlineKeyboardMarkup([[IB("👩 महिला", callback_data="own:woman"),
                                                             IB("👨 पुरुष", callback_data="own:man")],
                                                            [IB("👫 दोनों मिलकर", callback_data="own:both"),
                                                             IB("⏭️ नहीं बताना", callback_data="own:skip")]]))
    return OWNER


async def on_owner(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    v = q.data.split(":")[1]
    ctx.user_data["onb"]["owner_gender"] = None if v == "skip" else v
    await q.edit_message_text(f"{_step(ctx, 'area')}आपका काम गाँव, कस्बे या शहर में है?",
                              reply_markup=InlineKeyboardMarkup([[IB("🌾 गाँव", callback_data="area:village"),
                                                                  IB("🏘️ कस्बा", callback_data="area:town"),
                                                                  IB("🏙️ शहर", callback_data="area:city")]]))
    return AREA


async def on_area(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    onb = ctx.user_data["onb"]
    onb["area_type"] = q.data.split(":")[1]
    if onb.get("flow") == "p2":
        return await _finish_hisaab(update, ctx)
    return await _finish_grahak(update, ctx)


async def _finish_hisaab(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    """Hisaab bot sign-up: save at once (no AI profile, no buyer search) and go straight to today's stock."""
    q = update.callback_query
    onb = {k: v for k, v in ctx.user_data.pop("onb", {}).items() if k != "flow"}
    b = services.finish_hisaab_onboarding(db, owner_uid(update), q.message.chat_id, onb)
    await q.edit_message_text(f"✅ {b['biz_name']} का खाता तैयार है।")
    await q.message.reply_text(
        "अब से आप यहाँ:\n"
        f"• {bot_hisaab.BTN_WRITE} — बोलकर, लिखकर या डायरी की फ़ोटो से बिक्री, ख़रीद और उधार\n"
        f"• {bot_hisaab.BTN_BOOK} — कौन-सा माल ख़त्म होने वाला है, किससे कितने पैसे लेने हैं\n"
        f"• {bot_plan.BTN_PLAN} — आज किससे पैसे माँगें, कौन दोबारा माल लेगा\n"
        f"• {bot_money.BTN_ACCOUNT} — हफ़्ते का हिसाब, CA के लिए रिपोर्ट\n\n"
        "हर सुबह बकाया उधार और कम स्टॉक की याद, हर शाम दिन का हिसाब।" + other_bot_hint(ctx),
        reply_markup=menu(ctx))
    p = money.current_plan(db, owner_uid(update))
    if p["plan"] == "plus":
        await q.message.reply_text(f"🎁 पहले 30 दिन प्लस मुफ़्त ({p['valid_until']} तक)। कोई पैसा नहीं, "
                                   "कुछ अपने-आप नहीं कटेगा।")
    ctx.user_data["mode"] = "opening"
    await q.message.reply_text(bot_hisaab.OPENING_HELP, parse_mode="Markdown")
    return ConversationHandler.END


async def _finish_grahak(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    onb = ctx.user_data["onb"]
    onb.pop("flow", None)
    await q.edit_message_text("🙏 धन्यवाद! आपका व्यापार समझ रहे हैं और आसपास के ग्राहक ढूँढ रहे हैं… (30 सेकंड)")
    await ctx.bot.send_chat_action(q.message.chat_id, ChatAction.TYPING)
    b = await services.finish_onboarding(db, owner_uid(update), q.message.chat_id, onb)
    await q.message.reply_text(services.profile_text(b) + other_bot_hint(ctx), reply_markup=menu(ctx))
    p = money.current_plan(db, owner_uid(update))
    if p["plan"] == "plus":
        await q.message.reply_text(f"🎁 पहले 30 दिन प्लस मुफ़्त ({p['valid_until']} तक): रोज़ "
                                   f"{p['leads_per_day']} नए ग्राहक। कोई पैसा नहीं, कुछ अपने-आप नहीं कटेगा।")
    bt = BUSINESS_TYPES.get(b.get("btype") or "other")
    if bt and bt.b2c:
        await q.message.reply_text(
            "💡 आप ज़्यादातर आम ग्राहकों को बेचते हैं। इसलिए पहले '🌐 ऑनलाइन दिखें' से Google पर मुफ़्त लिस्टिंग "
            "बनाइए और '✍️ पोस्ट / लिस्टिंग' से WhatsApp स्टेटस/ग्रुप के लिए ऑफ़र लिखवाइए। नीचे वे संस्थाएँ "
            "(स्कूल, दफ़्तर, होटल…) मिलेंगी जो एक साथ ज़्यादा माल ले सकती हैं।")
    if b.get("lat") is None:
        await q.message.reply_text("⚠️ आपकी जगह नक्शे पर नहीं मिली। ⚙️ प्रोफ़ाइल से लोकेशन 📍 भेज दीजिए।")
    elif onb["capacity"] == "none":
        await q.message.reply_text("ठीक है। जब ज़्यादा माल बना सकें, '🔍 नए ग्राहक' दबाइए।")
    else:
        await send_leads(q.message.chat_id, owner_uid(update), ctx, intro="🎯 आज के नए ग्राहक:")
    ctx.user_data.pop("onb", None)
    return ConversationHandler.END


async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    ctx.user_data.pop("onb", None)
    await update.effective_message.reply_text("रोक दिया। /start से फिर शुरू कर सकते हैं।", reply_markup=menu(ctx))
    return ConversationHandler.END


# ============================================================ leads
def lead_keyboard(lead: dict) -> InlineKeyboardMarkup:
    i = lead["id"]
    rows = [[IB("✍️ मैसेज बनाओ", callback_data=f"ld:{i}:pitch"),
             IB("🗺️ नक्शा", url=services.map_link(lead["lat"], lead["lon"], lead.get("name"), lead.get("address")))],
            [IB("📞 बात हुई", callback_data=f"ld:{i}:called"), IB("👍 रुचि है", callback_data=f"ld:{i}:interested")],
            [IB("🎉 ऑर्डर मिला", callback_data=f"ld:{i}:order"), IB("👎 नहीं चाहिए", callback_data=f"ld:{i}:no")],
            [IB("🚫 दोबारा संपर्क न करें", callback_data=f"ld:{i}:dnc")]]
    return InlineKeyboardMarkup(rows)


async def send_leads(chat_id: int, user_id: int, ctx: ContextTypes.DEFAULT_TYPE, intro: str = "") -> None:
    b = db.get_business(user_id)
    if not b:
        await ctx.bot.send_message(chat_id, "पहले /start से अपना व्यापार बताइए 🙏")
        return
    await ctx.bot.send_chat_action(chat_id, ChatAction.TYPING)
    if (db.shown_today(user_id) < money.leads_cap(db, user_id, settings.leads_per_day)
            and not db.next_new_leads(user_id, 1)):
        await ctx.bot.send_message(chat_id, "🔎 नक्शे और इंटरनेट पर आपके आसपास के ग्राहक ढूँढ रहे हैं… "
                                            "(1 मिनट तक लग सकता है)")
    leads, note = await services.todays_leads(db, b)
    if note == "cap":
        cap = money.leads_cap(db, user_id, settings.leads_per_day)
        await ctx.bot.send_message(chat_id, f"आज के {cap} ग्राहक दिखा दिए हैं ✅ "
                                            "पहले इनसे बात कीजिए — कल सुबह नए मिलेंगे।\n'📋 मेरे ग्राहक' में सब देखें।")
        return
    if note == "empty":
        btns = [IB(f"{k} किमी तक देखें", callback_data=f"widen:{k}") for k in (25, 50) if k > (b.get("radius_km") or 0)]
        await ctx.bot.send_message(
            chat_id, "आपके दायरे में नक्शे पर अभी और दुकानें नहीं मिलीं। दायरा बढ़ाएँ, या आसपास के बाज़ार "
                     "में जाकर दुकानों के नाम हमें लिखकर भेजें।", reply_markup=_grid(btns) if btns else None)
        return
    if intro:
        await ctx.bot.send_message(chat_id, intro + "\n(हर ग्राहक के नीचे बटन से बताते रहिए कि क्या हुआ)")
    for l in leads:
        await ctx.bot.send_message(chat_id, services.lead_card(l), reply_markup=lead_keyboard(l))


async def on_lead_action(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    _, lead_id, action = q.data.split(":")
    lead = db.get_lead(int(lead_id))
    if not lead or lead["user_id"] != owner_uid(update):
        await q.answer("यह ग्राहक नहीं मिला", show_alert=True)
        return
    b = db.get_business(owner_uid(update))
    if action == "pitch":
        await q.answer("मैसेज लिख रहे हैं…")
        text = await ai.write_pitch(b, lead["buyer_type"], lead.get("name"))
        db.log(b["user_id"], "pitch_made", {"lead": lead["id"]})
        wa = services.whatsapp_link(lead.get("phone"), text)
        kb = InlineKeyboardMarkup([[IB("📲 WhatsApp पर खुद भेजें", url=wa)]]) if wa else None
        tip = ("👆 बटन दबाने पर आपका WhatsApp खुलेगा, मैसेज भरा होगा — देखकर खुद भेजें।" if wa else
               "इस ग्राहक का WhatsApp नंबर नहीं है — फ़ोन पर या जाकर यही बात कहें।")
        await q.message.reply_text(f"{text}\n\n—\n{tip}", reply_markup=kb)
        return
    db.set_status(lead["id"], action)
    db.log(b["user_id"], "lead_status", {"lead": lead["id"], "status": action})
    lead = db.get_lead(lead["id"])
    await q.answer(services.STATUS_HI[action])
    await q.edit_message_text(services.lead_card(lead),
                              reply_markup=None if action in ("no", "dnc") else lead_keyboard(lead))
    if action == "order":
        services.lead_to_customer(db, lead)  # Phase 2.1: won buyer joins the books as a customer
        ctx.user_data["await_order"] = lead["id"]
        await q.message.reply_text("🎉 बधाई हो! कितने रुपये का ऑर्डर मिला? सिर्फ़ नंबर लिखें (जैसे 2500), "
                                   "या 'छोड़ें' लिखें।")
    elif action == "dnc":
        await q.message.reply_text("ठीक है, इस नंबर को आगे कभी नहीं दिखाएँगे।")


async def on_widen(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer("ढूँढ रहे हैं…")
    b = db.get_business(owner_uid(update))
    b["radius_km"] = int(q.data.split(":")[1])
    db.save_business(b["user_id"], b["chat_id"], b)
    await services.refresh_pool(db, b)
    await send_leads(q.message.chat_id, b["user_id"], ctx)


# ============================================================ menu items
async def my_leads(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    uid = owner_uid(update)
    active = db.leads_by_status(uid, ("interested", "called", "shown"))[:8]
    orders = db.leads_by_status(uid, ("order",))
    if not active and not orders:
        await update.message.reply_text("अभी कोई ग्राहक नहीं। '🔍 नए ग्राहक' दबाइए।", reply_markup=menu(ctx))
        return
    summary = f"🎉 ऑर्डर देने वाले ग्राहक: {len(orders)}\n" + "\n".join(
        f"• {o.get('name') or 'ग्राहक'} — ₹{o.get('order_value') or '?'}" for o in orders[:5])
    await update.message.reply_text(summary + "\n\nआगे बात करनी है 👇", reply_markup=menu(ctx))
    for l in active:
        await update.message.reply_text(services.lead_card(l), reply_markup=lead_keyboard(l))


async def post_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    btns = [IB("👥 ग्रुप में डालने की पोस्ट", callback_data="post:group"),
            IB("🗺️ Google पर विवरण", callback_data="post:google"),
            IB("🏬 IndiaMART लिस्टिंग", callback_data="post:indiamart"),
            IB("🪔 त्योहार/सीज़न मैसेज", callback_data="post:festival")]
    await update.message.reply_text("क्या लिखकर दूँ? (आप इसे कॉपी करके खुद पोस्ट करेंगे)", reply_markup=_grid(btns, 1))


async def on_post(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer("लिख रहे हैं…")
    b = db.get_business(owner_uid(update))
    kind = q.data.split(":")[1]
    text = await ai.write_post(b, kind)
    db.log(b["user_id"], "post_made", {"kind": kind})
    where = {"group": "अपने व्यापारी/मोहल्ला WhatsApp या Facebook ग्रुप में (ग्रुप के नियम मानते हुए) खुद डालें।",
             "google": "business.google.com पर अपनी प्रोफ़ाइल के विवरण में डालें।",
             "indiamart": "seller.indiamart.com पर मुफ़्त लिस्टिंग में डालें।",
             "festival": "सिर्फ़ अपने पुराने ग्राहकों को भेजें।"}[kind]
    await q.message.reply_text(f"{text}\n\n—\n📌 {where}\n(अपना फ़ोन नंबर खुद जोड़ें)")


async def stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(services.funnel_text(db, owner_uid(update)), reply_markup=menu(ctx))


async def online(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    b = db.get_business(owner_uid(update))
    ideas = "\n".join(f"• {i}" for i in ((b or {}).get("profile") or {}).get("growth_ideas_hi", [])[:3])
    kb = InlineKeyboardMarkup([
        [IB("🗺️ Google पर मुफ़्त लिस्टिंग", url="https://business.google.com/")],
        [IB("🏬 IndiaMART पर बेचें", url="https://seller.indiamart.com/")],
        [IB("🏛️ सरकारी खरीद: GeM", url="https://gem.gov.in/")],
        [IB("📄 Udyam पंजीकरण (मुफ़्त)", url="https://udyamregistration.gov.in/")]])
    await update.message.reply_text(
        "🌐 ऑनलाइन दिखने के 4 मुफ़्त तरीके — '✍️ पोस्ट / लिस्टिंग' से विवरण लिखवा लीजिए।\n\n"
        f"आपके लिए इस हफ्ते:\n{ideas}\n\nमदद चाहिए तो JECP टीम से मिलें।", reply_markup=kb)


async def profile(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    b = db.get_business(owner_uid(update))
    if not b:
        await update.message.reply_text("पहले /start लिखें 🙏")
        return
    kb = InlineKeyboardMarkup([[IB("✏️ फिर से बताएँ", callback_data="prof:redo")],
                               [IB("🗑️ मेरा सारा डेटा मिटाएँ", callback_data="prof:delete")]])
    text = services.hisaab_profile_text(b) if phase(ctx) == "2" else services.profile_text(b)
    await update.message.reply_text(text, reply_markup=kb)


async def on_profile_action(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int | None:
    q = update.callback_query
    await q.answer()
    if q.data == "prof:delete":
        await q.edit_message_text("पक्का? इससे आपकी प्रोफ़ाइल और सारे ग्राहक हमेशा के लिए मिट जाएँगे।",
                                  reply_markup=InlineKeyboardMarkup([[IB("हाँ, मिटाएँ", callback_data="prof:delete_yes"),
                                                                      IB("नहीं", callback_data="prof:keep")]]))
    elif q.data == "prof:delete_yes":
        db.delete_user(owner_uid(update))
        await q.edit_message_text("✅ आपका सारा डेटा मिटा दिया गया। फिर से शुरू करने के लिए /start लिखें।")
    elif q.data == "prof:keep":
        await q.edit_message_text("ठीक है, कुछ नहीं मिटाया।")
    return None


async def delete_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("क्या आप अपना सारा डेटा मिटाना चाहते हैं?",
                                    reply_markup=InlineKeyboardMarkup([[IB("हाँ, मिटाएँ", callback_data="prof:delete_yes"),
                                                                        IB("नहीं", callback_data="prof:keep")]]))


# ============================================================ add a shop (signboard scan)
def _shop_preview(shop: dict) -> str:
    bt = BUYERS.get(shop.get("buyer_type") or "")
    return (f"🏪 {shop.get('name') or 'नाम नहीं पढ़ पाए'}\n📞 {shop.get('phone') or 'नंबर नहीं मिला'}\n"
            f"🏷️ {bt.hi if bt else 'प्रकार चुनें'}" + (f"\n📍 {shop['address']}" if shop.get("address") else ""))


def _type_kb() -> InlineKeyboardMarkup:
    return _grid([IB(b.hi, callback_data=f"shoptype:{b.id}") for b in BUYERS.values()])


async def _ask_confirm(msg, shop: dict) -> None:
    kb = InlineKeyboardMarkup([[IB("✅ सही है, जोड़ें", callback_data="shop:save")],
                               [IB("🏷️ प्रकार बदलें", callback_data="shop:type"), IB("❌ रद्द", callback_data="shop:cancel")]])
    await msg.reply_text("यह दुकान मिली 👇\n\n" + _shop_preview(shop), reply_markup=kb)
    await msg.reply_text("अगर आप अभी इसी दुकान पर हैं तो 📍 लोकेशन भेज दें (नक्शे पर सही जगह दिखेगी)।",
                         reply_markup=LOC_KB)


async def add_shop_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not db.get_business(owner_uid(update)):
        await update.message.reply_text("पहले /start से अपना व्यापार बताइए 🙏")
        return
    ctx.user_data["adding_shop"] = True
    await update.message.reply_text(
        "📸 बाज़ार में जो दुकान/ढाबा/होटल आपका माल ले सकता है, उसके *बोर्ड* या *विज़िटिंग कार्ड* की फ़ोटो भेजें — "
        "नाम और नंबर हम पढ़ लेंगे।\n\nया लिखकर भेजें: `दुकान का नाम, मोबाइल नंबर, जगह`\n\n"
        "आपकी जोड़ी दुकानें आपके ग्राहकों में आएँगी, और इलाके की साझा सूची बढ़ेगी।", parse_mode="Markdown")


async def on_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if not db.get_business(owner_uid(update)):
        await update.message.reply_text("पहले /start से अपना व्यापार बताइए 🙏")
        return
    file_id = update.message.photo[-1].file_id
    if phase(ctx) == "2" or ctx.user_data.get("mode") in ("entry", "opening"):  # hisaab bot: photos are registers/bills
        await bot_hisaab.process_ledger_photo(update, ctx, await _photo_b64(ctx, file_id))
        return
    if phase(ctx) == "1":  # buyers bot: photos are shop signboards
        ctx.user_data.pop("adding_shop", None)
        await process_signboard(update, ctx, file_id)
        return
    if not ctx.user_data.pop("adding_shop", False):
        ctx.user_data["pending_photo"] = file_id
        await update.message.reply_text("यह फ़ोटो किस बारे में है?", reply_markup=InlineKeyboardMarkup([
            [IB("🏪 किसी दुकान का बोर्ड / कार्ड", callback_data="ph:shop")],
            [IB("📒 मेरा रजिस्टर / बिल / स्टॉक", callback_data="ph:ledger")]]))
        return
    await process_signboard(update, ctx, file_id)


async def _photo_b64(ctx: ContextTypes.DEFAULT_TYPE, file_id: str) -> str:
    import base64

    f = await ctx.bot.get_file(file_id)
    return base64.b64encode(bytes(await f.download_as_bytearray())).decode()


async def on_photo_choice(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    file_id = ctx.user_data.pop("pending_photo", None)
    if not file_id:
        await q.edit_message_text("फ़ोटो फिर से भेजें।")
        return
    await q.edit_message_text("ठीक है, पढ़ रहे हैं…")
    if q.data == "ph:ledger":
        await bot_hisaab.process_ledger_photo(update, ctx, await _photo_b64(ctx, file_id))
    else:
        await process_signboard(update, ctx, file_id)


async def process_signboard(update: Update, ctx: ContextTypes.DEFAULT_TYPE, file_id: str) -> None:
    msg = update.effective_message
    if not settings.ai_enabled:
        ctx.user_data["adding_shop"] = True
        await msg.reply_text("फ़ोटो पढ़ने की सुविधा अभी बंद है। दुकान का नाम, मोबाइल नंबर और जगह लिखकर भेजें।")
        return
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    scan = await ai.read_signboard(await _photo_b64(ctx, file_id))
    shop = services.shop_from_scan(scan) if scan else None
    if not shop or not (shop.get("name") or shop.get("phone")):
        ctx.user_data["adding_shop"] = True
        await update.message.reply_text("इस फ़ोटो से दुकान का नाम/नंबर नहीं पढ़ पाए 🙁 साफ़ फ़ोटो भेजें, "
                                        "या नाम और नंबर लिखकर भेजें।")
        return
    db.log(owner_uid(update), "signboard_scanned", {"has_phone": bool(shop.get("phone"))})
    ctx.user_data["pending_shop"] = shop
    if not shop.get("buyer_type"):
        await update.message.reply_text(_shop_preview(shop) + "\n\nयह किस तरह की दुकान है?", reply_markup=_type_kb())
        return
    await _ask_confirm(update.message, shop)


async def on_shop_action(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    shop = ctx.user_data.get("pending_shop")
    if not shop:
        await q.edit_message_text("यह दुकान पहले ही जुड़ चुकी या रद्द हो चुकी है।")
        return
    if q.data.startswith("shoptype:"):
        shop["buyer_type"] = q.data.split(":", 1)[1]
        await q.edit_message_text(_shop_preview(shop))
        await _ask_confirm(q.message, shop)
    elif q.data == "shop:type":
        await q.edit_message_reply_markup(_type_kb())
    elif q.data == "shop:cancel":
        ctx.user_data.pop("pending_shop", None)
        await q.edit_message_text("रद्द किया।")
        await q.message.reply_text("ठीक है 👍", reply_markup=menu(ctx))
    elif q.data == "shop:save":
        ctx.user_data.pop("pending_shop", None)
        b = db.get_business(owner_uid(update))
        lead, is_new = services.save_shop(db, b, shop)
        await q.edit_message_text("✅ जुड़ गई!" + ("" if is_new else " (यह दुकान पहले से सूची में थी)"))
        await q.message.reply_text(f"इलाके की साझा सूची में अब {db.directory_count()} दुकानें हैं 🙌", reply_markup=menu(ctx))
        if lead:
            await q.message.reply_text(services.lead_card(lead), reply_markup=lead_keyboard(lead))


async def on_location_msg(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    loc = update.message.location
    shop = ctx.user_data.get("pending_shop")
    if shop:
        shop["lat"], shop["lon"], shop["loc_exact"] = loc.latitude, loc.longitude, True
        await update.message.reply_text("📍 दुकान की लोकेशन जुड़ गई। ऊपर '✅ सही है, जोड़ें' दबाएँ।", reply_markup=menu(ctx))
        return
    b = db.get_business(owner_uid(update))
    if b:
        b["lat"], b["lon"] = loc.latitude, loc.longitude
        db.save_business(b["user_id"], b["chat_id"], b)
        await update.message.reply_text("📍 आपके व्यापार की लोकेशन अपडेट हो गई। अब '🔍 नए ग्राहक' दबाएँ।",
                                        reply_markup=menu(ctx))


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    text = (update.message.text or "").strip()
    uid = owner_uid(update)
    if text == "⏭️ लोकेशन छोड़ें":
        await update.message.reply_text("ठीक है।", reply_markup=menu(ctx))
        return
    if ctx.user_data.pop("adding_shop", False):
        shop = services.parse_shop_text(text)
        if not shop.get("name") and not shop.get("phone"):
            await update.message.reply_text("नाम या नंबर समझ नहीं आया। फिर से '📸 दुकान जोड़ें' दबाएँ।", reply_markup=menu(ctx))
            return
        ctx.user_data["pending_shop"] = shop
        await update.message.reply_text(_shop_preview(shop) + "\n\nयह किस तरह की दुकान है?", reply_markup=_type_kb())
        return
    if ctx.user_data.get("await_order"):
        lead_id = ctx.user_data.pop("await_order")
        m = re.search(r"\d[\d,]*", text)
        if m:
            amount = int(m.group().replace(",", ""))
            db.set_status(lead_id, "order", amount)
            db.log(uid, "order_value", {"lead": lead_id, "amount": amount})
            await update.message.reply_text(f"✅ ₹{amount:,} दर्ज किया। '📈 मेरी प्रगति' में देखें।", reply_markup=menu(ctx))
        else:
            await update.message.reply_text("ठीक है।", reply_markup=menu(ctx))
        return
    if not db.get_business(uid):
        await update.message.reply_text("नमस्ते 🙏 शुरू करने के लिए /start दबाएँ।")
        return
    if has(ctx, "2") and (await bot_money.route_text(update, ctx, text) or
                          await bot_hisaab.route_text(update, ctx, text)):
        return
    await ctx.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    db.log(uid, "question", {"len": len(text)})
    await update.message.reply_text(await ai.advise(db.get_business(uid), text), reply_markup=menu(ctx))


async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    if has(ctx, "2"):
        await bot_hisaab.on_voice(update, ctx)
        return
    # Phase 1 bot: a voice question gets a spoken-style answer
    from . import stt

    if not db.get_business(owner_uid(update)):
        await update.message.reply_text("पहले /start से अपना व्यापार बताइए 🙏")
        return
    if not stt.enabled():
        await update.message.reply_text("🎙️ आवाज़ समझने की सुविधा अभी चालू नहीं है — कृपया लिखकर भेजें।",
                                        reply_markup=menu(ctx))
        return
    voice = update.message.voice or update.message.audio
    text = await stt.transcribe(bytes(await (await voice.get_file()).download_as_bytearray()))
    if not text:
        await update.message.reply_text("🙁 आवाज़ साफ़ नहीं सुनाई दी। फिर से बोलिए या लिखिए।")
        return
    await update.message.reply_text(f"🎙️ सुना: “{text}”")
    await update.message.reply_text(await ai.advise(db.get_business(owner_uid(update)), text), reply_markup=menu(ctx))


async def menu_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("मेनू 👇", reply_markup=menu(ctx))


async def leads_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await send_leads(update.effective_chat.id, owner_uid(update), ctx)


# ============================================================ scheduled nudges
async def morning_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    for b in db.active_businesses():
        if has(ctx, "2"):  # Phase 2 bot: restock + money due
            try:
                await bot_hisaab.morning_ledger(ctx, b)
            except Exception as e:
                log.warning("morning ledger failed for %s: %s", b["user_id"], e)
        if not has(ctx, "1"):
            continue
        try:  # Phase 1 bot: existing customers due to re-order come before strangers
            await bot_plan.send_plan(b["chat_id"], b["user_id"], ctx, only_reorder=True,
                                     quiet_if_empty=True)
        except Exception as e:
            log.warning("morning plan failed for %s: %s", b["user_id"], e)
        if b.get("capacity") == "none" or db.shown_today(b["user_id"]) > 0:
            continue
        try:
            await send_leads(b["chat_id"], b["user_id"], ctx, intro="☀️ सुप्रभात! आज के नए ग्राहक:")
        except Exception as e:
            log.warning("morning job failed for %s: %s", b["user_id"], e)


async def evening_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    cutoff = (datetime.now(IST) - timedelta(days=2)).isoformat(timespec="seconds")
    for b in db.active_businesses():
        stale = db.stale_followups(b["user_id"], cutoff)
        if not stale:
            continue
        try:
            await ctx.bot.send_message(b["chat_id"], "🌙 इनसे दोबारा बात करने का समय है — क्या हुआ, बटन से बताइए:")
            for l in stale:
                await ctx.bot.send_message(b["chat_id"], services.lead_card(l), reply_markup=lead_keyboard(l))
        except Exception as e:
            log.warning("evening job failed for %s: %s", b["user_id"], e)


async def weekly_job(ctx: ContextTypes.DEFAULT_TYPE) -> None:
    for b in db.active_businesses():
        try:
            parts = []
            if has(ctx, "1"):
                parts.append(services.funnel_text(db, b["user_id"]))
            if has(ctx, "2") and ledger.has_ledger(db, b["user_id"]):
                parts.append(ledger.week_card_text(ledger.week_card(db, b["user_id"])))
            if not parts:
                continue
            await ctx.bot.send_message(b["chat_id"], "\n\n".join(parts))
        except Exception as e:
            log.warning("weekly job failed for %s: %s", b["user_id"], e)


# ============================================================ app
def build_app(phase_name: str = "all", token: str | None = None) -> Application:
    """phase_name: '1' = new-buyers bot, '2' = hisaab + account bot, 'all' = one bot with everything."""
    token = token or settings.telegram_token
    if not token:
        raise SystemExit("No bot token. Copy .env.example to .env and add TELEGRAM_BOT_TOKEN_PHASE1 / _PHASE2.")
    app = Application.builder().token(token).build()
    app.bot_data["phase"] = phase_name
    p1, p2 = phase_name in ("1", "all"), phase_name in ("2", "all")
    onboarding = ConversationHandler(
        entry_points=[CommandHandler("start", start), CallbackQueryHandler(start, pattern=r"^prof:redo$")],
        states={
            CONSENT: [CallbackQueryHandler(on_consent, pattern=r"^consent:")],
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_name)],
            BTYPE: [CallbackQueryHandler(on_btype, pattern=r"^bt:")],
            PRODUCTS: [MessageHandler(filters.TEXT & ~filters.COMMAND, on_products),
                       CallbackQueryHandler(on_products, pattern=r"^prod:skip$")],
            LOCATION: [MessageHandler((filters.LOCATION | filters.TEXT) & ~filters.COMMAND, on_location)],
            BUYERS_SEL: [CallbackQueryHandler(on_buyer_toggle, pattern=r"^by:")],
            RADIUS: [CallbackQueryHandler(on_radius, pattern=r"^rad:")],
            CAPACITY: [CallbackQueryHandler(on_capacity, pattern=r"^cap:")],
            OWNER: [CallbackQueryHandler(on_owner, pattern=r"^own:")],
            AREA: [CallbackQueryHandler(on_area, pattern=r"^area:")],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )
    app.add_handler(onboarding)
    # common to both bots
    app.add_handler(CommandHandler("delete", delete_cmd))
    app.add_handler(CommandHandler("menu", menu_cmd))
    app.add_handler(CallbackQueryHandler(on_profile_action, pattern=r"^prof:(delete|delete_yes|keep)$"))
    app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_PROFILE)}$"), profile))
    if p1:  # Phase 1: new buyers
        app.add_handler(CommandHandler("leads", leads_cmd))
        app.add_handler(CommandHandler("stats", stats))
        app.add_handler(CallbackQueryHandler(on_lead_action, pattern=r"^ld:"))
        app.add_handler(CallbackQueryHandler(on_widen, pattern=r"^widen:"))
        app.add_handler(CallbackQueryHandler(on_post, pattern=r"^post:"))
        app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_LEADS)}$"), leads_cmd))
        app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_MY)}$"), my_leads))
        app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_POST)}$"), post_menu))
        app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_STATS)}$"), stats))
        app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_ONLINE)}$"), online))
        app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_ADD)}$"), add_shop_menu))
        app.add_handler(CallbackQueryHandler(on_shop_action, pattern=r"^(shop:|shoptype:)"))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.LOCATION, on_location_msg))
    app.add_handler(CallbackQueryHandler(on_photo_choice, pattern=r"^ph:"))
    bot_plan.register(app)  # 📞 आज किसे फ़ोन करें — both bots
    if p2:  # Phase 2 + 2.1 + 3: hisaab and the money layer
        bot_hisaab.register(app)
        bot_money.register(app)
    else:  # admins can still use /admin etc. on the Phase 1 bot
        bot_money.register_admin(app)
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))

    app.add_error_handler(on_error)
    jq = app.job_queue
    jq.run_daily(morning_job, time=time(settings.morning_hour, 0, tzinfo=IST), name="morning")
    if p1:
        jq.run_daily(evening_job, time=time(settings.evening_hour, 0, tzinfo=IST), name="evening")
    jq.run_daily(weekly_job, time=time(18, 0, tzinfo=IST), days=(0,), name="weekly")  # Sunday
    return app


async def on_error(update: object, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Never leave an owner with silence: log the error and reply politely."""
    log.exception("Handler error: %s", ctx.error)
    try:
        if isinstance(update, Update) and update.effective_message:
            await update.effective_message.reply_text("🙏 माफ़ कीजिए, कुछ गड़बड़ हो गई। एक बार फिर कोशिश कीजिए, "
                                                      "या /menu दबाइए।")
        if isinstance(update, Update) and update.callback_query:
            await update.callback_query.answer()
    except Exception:
        pass


def apps_from_settings(only: str | None = None) -> list[Application]:
    """Two tokens -> two bots; one TELEGRAM_BOT_TOKEN -> one bot with everything."""
    apps = []
    if settings.telegram_token_phase1 or settings.telegram_token_phase2:
        if settings.telegram_token_phase1 and only in (None, "1"):
            apps.append(build_app("1", settings.telegram_token_phase1))
        if settings.telegram_token_phase2 and only in (None, "2"):
            apps.append(build_app("2", settings.telegram_token_phase2))
    elif settings.telegram_token:
        apps.append(build_app("all", settings.telegram_token))
    if not apps:
        raise SystemExit("No bot token found. Put TELEGRAM_BOT_TOKEN_PHASE1 and TELEGRAM_BOT_TOKEN_PHASE2 in .env "
                         "(see .env.example).")
    return apps


async def run_apps(apps: list[Application]) -> None:
    """Run several bots in one process (they share the same database)."""
    import asyncio

    from . import health

    names: list[str] = []
    for app in apps:
        await app.initialize()
        await app.start()
        await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
        me = await app.bot.get_me()
        names.append(f"@{me.username}")
        log.info("Bot @%s running (phase %s)", me.username, app.bot_data["phase"])
    server = await health.start(names)  # only when the host gives a PORT (Render): keeps the service awake
    try:
        await asyncio.Event().wait()  # until Ctrl+C
    finally:
        if server:
            server.close()
        for app in apps:
            await app.updater.stop()
            await app.stop()
            await app.shutdown()


def main() -> None:
    import argparse
    import asyncio

    p = argparse.ArgumentParser(description="Run the Vyapar Sahayak Telegram bot(s)")
    p.add_argument("--phase", choices=["1", "2"], help="run only one of the two bots")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    apps = apps_from_settings(a.phase)
    log.info("AI: %s (%s, %s) · Voice: %s · Google Places: %s", settings.ai_enabled, settings.llm_provider,
             settings.llm_model, __import__("vyapar.stt", fromlist=["enabled"]).enabled(),
             bool(settings.google_places_key))
    try:
        asyncio.run(run_apps(apps))
    except KeyboardInterrupt:
        log.info("Stopped.")


if __name__ == "__main__":
    main()
