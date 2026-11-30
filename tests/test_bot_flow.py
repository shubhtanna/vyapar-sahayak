"""Drive the real Telegram handlers with a fake Telegram server (no network)."""
import asyncio
import itertools
import time

from telegram import Update
from telegram.ext import Application, ExtBot

from vyapar import bot as botmod
from vyapar import services
from vyapar.db import DB

USER = {"id": 42, "is_bot": False, "first_name": "Ram"}
CHAT = {"id": 42, "type": "private"}
_ids = itertools.count(1)


class FakeBot(ExtBot):
    sent: list = []

    async def _post(self, endpoint, data=None, *args, **kwargs):  # noqa: D401
        if endpoint == "getMe":
            return {"id": 1, "is_bot": True, "first_name": "VS", "username": "vs_bot",
                    "can_join_groups": True, "can_read_all_group_messages": False, "supports_inline_queries": False}
        FakeBot.sent.append((endpoint, data or {}))
        if endpoint in ("sendMessage", "editMessageText"):
            return {"message_id": next(_ids), "date": int(time.time()), "chat": CHAT,
                    "text": (data or {}).get("text", "")}
        return True


def msg(text=None, location=None):
    m = {"message_id": next(_ids), "date": int(time.time()), "chat": CHAT, "from": USER}
    if text is not None:
        m["text"] = text
        if text.startswith("/"):
            m["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    if location:
        m["location"] = location
    return {"update_id": next(_ids), "message": m}


def cb(data):
    return {"update_id": next(_ids), "callback_query": {
        "id": str(next(_ids)), "from": USER, "chat_instance": "ci", "data": data,
        "message": {"message_id": next(_ids), "date": int(time.time()), "chat": CHAT,
                    "from": {"id": 1, "is_bot": True, "first_name": "VS"}, "text": "x"}}}


def texts(endpoint="sendMessage"):
    return [d.get("text", "") for e, d in FakeBot.sent if e == endpoint]


def test_full_phase1_flow(monkeypatch):
    db = DB(":memory:")
    monkeypatch.setattr(botmod, "db", db)

    async def fake_refresh(db_, b, radius_km=None):  # no network: two buyers near Deoria
        return {"added": db_.upsert_leads(b["user_id"], [
            {"source": "osm", "source_id": "n/1", "name": "Gupta Kirana", "buyer_type": "kirana",
             "phone": "+919839012345", "lat": 26.505, "lon": 83.78, "distance_km": 0.4, "score": 2.5,
             "reason": "किराना · 0.4 किमी"},
            {"source": "osm", "source_id": "n/2", "name": "Highway Dhaba", "buyer_type": "dhaba",
             "phone": None, "lat": 26.51, "lon": 83.79, "distance_km": 1.4, "score": 1.5, "reason": "ढाबा"}])}
    monkeypatch.setattr(services, "refresh_pool", fake_refresh)

    FakeBot.sent = []
    application = Application.builder().bot(FakeBot("1:T")).build()
    real = botmod.build_app

    def build_with_fake():
        # reuse build_app's handler wiring on an app that uses the fake bot
        orig_builder = Application.builder

        class B:
            def token(self, _):
                return self

            def build(self):
                return application
        monkeypatch.setattr(Application, "builder", staticmethod(lambda: B()))
        try:
            return real()
        finally:
            monkeypatch.setattr(Application, "builder", orig_builder)

    monkeypatch.setattr(botmod.settings.__class__, "telegram_token", property(lambda s: "1:T"))
    app = build_with_fake()

    async def go():
        await app.initialize()
        for u in [msg("/start sakhi_ravi"), cb("consent:yes"), msg("श्याम मसाला उद्योग"), cb("bt:masala"),
                  msg("हल्दी, मिर्च"), msg("Deoria"), cb("by:done"), cb("rad:10"), cb("cap:double"),
                  cb("own:woman"), cb("area:village")]:
            await app.process_update(Update.de_json(u, app.bot))
        b = db.get_business(42)
        assert b and b["btype"] == "masala" and b["lat"] and b["radius_km"] == 10
        assert (b["owner_gender"], b["area_type"], b["referred_by"]) == ("woman", "village", "sakhi_ravi")
        sent = texts()
        assert any("आपका व्यापार" in t for t in sent), sent
        assert any("Gupta Kirana" in t for t in sent)  # first lead card delivered
        lead = db.leads_by_status(42, ("shown",))[0]

        await app.process_update(Update.de_json(cb(f"ld:{lead['id']}:pitch"), app.bot))
        pitch_msgs = [d for e, d in FakeBot.sent if e == "sendMessage" and "WhatsApp" in d.get("text", "")]
        assert pitch_msgs and "wa.me/919839012345" in str(pitch_msgs[-1].get("reply_markup"))

        await app.process_update(Update.de_json(cb(f"ld:{lead['id']}:order"), app.bot))
        await app.process_update(Update.de_json(msg("2500"), app.bot))
        assert db.funnel(42)["order_value"] == 2500

        await app.process_update(Update.de_json(msg(botmod.BTN_STATS), app.bot))
        assert "₹2,500" in texts()[-1]

        # typed shop entry -> type -> save -> joins directory and leads
        await app.process_update(Update.de_json(msg(botmod.BTN_ADD), app.bot))
        await app.process_update(Update.de_json(msg("Laxmi Sweets, 9415012345, Station Road"), app.bot))
        await app.process_update(Update.de_json(cb("shoptype:sweets"), app.bot))
        await app.process_update(Update.de_json(cb("shop:save"), app.bot))
        assert db.directory_count() == 1
        assert any("Laxmi Sweets" in t for t in texts())

        # erasure
        await app.process_update(Update.de_json(cb("prof:delete_yes"), app.bot))
        assert db.get_business(42) is None
        await app.shutdown()

    asyncio.run(go())
