"""📞 आज किसे फ़ोन करें — one daily call list: money to collect, customers due to re-order, season tip.
Works in both bots (they share one database)."""
from __future__ import annotations

import re

from telegram import InlineKeyboardButton as IB, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, ContextTypes, MessageHandler, filters

from . import insights, ledger, seasons, services
from .bot_money import uid as owner_uid
from .ledger import rupees

BTN_PLAN = "📞 आज किसे फ़ोन करें"
NO_HISTORY = ("अभी ग्राहकों का इतिहास कम है। हिसाब में बिक्री और उधार <b>ग्राहक के नाम के साथ</b> लिखिए "
              "(जैसे “गुप्ता जी को 20 पैकेट हल्दी बेचा 1200”) — फिर हम बताएँगे किसका दोबारा ऑर्डर आने वाला है "
              "और किससे पहले पैसे माँगें।")


def _db():
    from . import bot

    return bot.db


def _bot():
    from . import bot

    return bot


def collect_keyboard(p: dict, biz: dict, with_ledger: bool) -> InlineKeyboardMarkup | None:
    rows = []
    upi = (biz.get("profile") or {}).get("upi_id")
    wa = services.whatsapp_link(p.get("phone"), ledger.reminder_text(biz.get("biz_name") or "", p["name"],
                                                                      p["open_due"], upi)) if p.get("phone") else None
    if wa:
        rows.append([IB("📲 याद दिलाएँ (आप भेजें)", url=wa)])
    if with_ledger:
        if not p.get("phone"):
            rows.append([IB("📞 मोबाइल नंबर जोड़ें", callback_data=f"ud:{p['party_id']}:phone")])
        rows.append([IB("✅ पैसे मिले", callback_data=f"ud:{p['party_id']}:full"),
                     IB("✍️ कुछ मिले", callback_data=f"ud:{p['party_id']}:part")])
    return InlineKeyboardMarkup(rows) if rows else None


def reorder_keyboard(p: dict, biz: dict) -> InlineKeyboardMarkup | None:
    wa = services.whatsapp_link(p.get("phone"), insights.reorder_text(biz.get("biz_name") or "", p)) \
        if p.get("phone") else None
    return InlineKeyboardMarkup([[IB("📲 ऑर्डर के लिए पूछें (आप भेजें)", url=wa)]]) if wa else None


async def send_plan(chat_id: int, user_id: int, ctx: ContextTypes.DEFAULT_TYPE, only_reorder: bool = False,
                    quiet_if_empty: bool = False) -> bool:
    db = _db()
    b = db.get_business(user_id)
    if not b:
        await ctx.bot.send_message(chat_id, "पहले /start से अपना व्यापार बताइए 🙏")
        return False
    plan = insights.daily_plan(db, user_id)
    if only_reorder:
        plan["collect"] = []
    tip = seasons.tip(b.get("btype"))
    if not plan["collect"] and not plan["reorder"]:
        if quiet_if_empty:
            return False
        await ctx.bot.send_message(chat_id, (tip + "\n\n" if tip else "") + NO_HISTORY, parse_mode="HTML",
                                   reply_markup=_bot().menu(ctx))
        return True
    head = "📞 <b>आज किसे फ़ोन करें</b>"
    await ctx.bot.send_message(chat_id, head + ("\n" + tip if tip else ""), parse_mode="HTML")
    with_ledger = _bot().has(ctx, "2")
    for p in plan["collect"][:5]:
        late = f" · ⏰ {p['overdue_days']} दिन ऊपर" if p["overdue_days"] > 0 else ""
        await ctx.bot.send_message(
            chat_id, f"💰 {p['name']}: {rupees(p['open_due'])} बाकी{late}\n{insights.reliability(p)}"
                     + (f"\n📞 {p['phone']}" if p.get("phone") else ""),
            reply_markup=collect_keyboard(p, b, with_ledger))
    for p in plan["reorder"][:5]:
        cyc = f"हर ~{p['cycle_days']} दिन लेते हैं · " if p["cycle_days"] else "एक बार ऑर्डर दिया था · "
        avg = f" · औसत ऑर्डर {rupees(p['avg_order'])}" if p["avg_order"] else ""
        await ctx.bot.send_message(
            chat_id, f"🔁 {p['name']}: {cyc}आख़िरी ऑर्डर {p['days_since']} दिन पहले{avg}"
                     + ("" if p.get("phone") else "\n(नंबर नहीं है — हिसाब बॉट में जोड़ें या फ़ोन करें)"),
            reply_markup=reorder_keyboard(p, b))
    db.log(user_id, "plan_shown", {"collect": len(plan["collect"]), "reorder": len(plan["reorder"])})
    return True


async def plan_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    await send_plan(update.effective_chat.id, owner_uid(update), ctx)


async def customers_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """👥 ग्राहक कुंडली: every customer's cycle, value and paying habit."""
    q = update.callback_query
    if q:
        await q.answer()
    msg = update.effective_message
    profs = insights.customer_profiles(_db(), owner_uid(update))
    if not profs:
        await msg.reply_text(re.sub(r"</?b>", "", NO_HISTORY))
        return
    profs.sort(key=lambda p: -((p["avg_order"] or 0) * max(p["orders"], 1)))
    lines = []
    for p in profs[:12]:
        cyc = f"हर ~{p['cycle_days']} दिन" if p["cycle_days"] else f"{p['orders']} ऑर्डर"
        due = f" · बाकी {rupees(p['open_due'])}" if p["open_due"] else ""
        lines.append(f"• {p['name']}: {cyc} · औसत {rupees(p['avg_order'] or 0)}{due}\n   {insights.reliability(p)}")
    await msg.reply_text("👥 ग्राहक कुंडली (सबसे क़ीमती पहले)\n\n" + "\n".join(lines))


def register(app: Application) -> None:
    app.add_handler(MessageHandler(filters.Regex(f"^{re.escape(BTN_PLAN)}$"), plan_cmd))
    app.add_handler(CallbackQueryHandler(customers_cmd, pattern=r"^hb:cust$"))
