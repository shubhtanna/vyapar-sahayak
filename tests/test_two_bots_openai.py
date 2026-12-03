"""Two bots (Phase 1 + Phase 2) sharing one database, and the OpenAI request format."""
import asyncio
import json
from types import SimpleNamespace

from telegram import Update
from telegram.ext import Application

from vyapar import ai
from vyapar import bot as botmod
from vyapar import ledger
from vyapar.db import DB

from test_bot_flow import FakeBot
from test_phase3 import cb, msg, sent_to

OWNER = 42


def two_apps(monkeypatch, db):
    monkeypatch.setattr(botmod, "db", db)
    FakeBot.sent = []
    orig = Application.builder

    class B:
        def token(self, t):
            self.t = t
            return self

        def build(self):
            return orig().bot(FakeBot(self.t)).build()
    monkeypatch.setattr(Application, "builder", staticmethod(lambda: B()))
    a1, a2 = botmod.build_app("1", "1:P1"), botmod.build_app("2", "2:P2")
    monkeypatch.setattr(Application, "builder", orig)
    return a1, a2


def menu_texts():
    return [str(d.get("reply_markup")) for e, d in FakeBot.sent if e == "sendMessage"]


def test_two_bots_share_one_business(monkeypatch):
    db = DB(":memory:")
    a1, a2 = two_apps(monkeypatch, db)

    async def go():
        for a in (a1, a2):
            await a.initialize()
        s1 = lambda u: a1.process_update(Update.de_json(u, a1.bot))  # noqa: E731
        s2 = lambda u: a2.process_update(Update.de_json(u, a2.bot))  # noqa: E731

        # onboarding on the Phase 1 bot (no network: Deoria is a built-in town; empty lead pool is fine)
        async def no_refresh(*a, **k):
            return {"added": 0}
        monkeypatch.setattr(botmod.services, "refresh_pool", no_refresh)
        for u in [msg("/start"), cb("consent:yes"), msg("श्याम मसाला"), cb("bt:masala"), msg("हल्दी"),
                  msg("Deoria"), cb("by:done"), cb("rad:10"), cb("cap:double"), cb("own:man"), cb("area:town")]:
            await s1(u)
        assert db.get_business(OWNER)["biz_name"] == "श्याम मसाला"
        p1_menu = [m for m in menu_texts() if m.startswith("ReplyKeyboardMarkup")][-1]
        assert "नए ग्राहक" in p1_menu and "हिसाब लिखें" not in p1_menu  # Phase 1 bot shows only Phase 1 buttons

        # the same person opens the Phase 2 bot: no second onboarding, Phase 2 menu
        n = len(FakeBot.sent)
        await s2(msg("/start"))
        new = [d for e, d in FakeBot.sent[n:] if e == "sendMessage"]
        assert any("आपका स्वागत है" in d["text"] for d in new)
        assert "हिसाब लिखें" in str(new[-1]["reply_markup"]) and "नए ग्राहक" not in str(new[-1]["reply_markup"])

        # hisaab typed into the Phase 1 bot is NOT saved as hisaab; in the Phase 2 bot it is
        n = len(FakeBot.sent)
        await s1(msg("रमेश को 2000 उधार 30 दिन"))
        assert not any("मैंने यह समझा" in d.get("text", "") for e, d in FakeBot.sent[n:])
        await s2(msg("रमेश को 2000 उधार 30 दिन"))
        await s2(cb("en:save"))
        assert ledger.receivables(db, OWNER)[0]["due"] == 2000

        # Phase 1 buttons don't work on the Phase 2 bot and vice versa
        n = len(FakeBot.sent)
        await s2(msg("📸 दुकान जोड़ें"))
        assert not any("बोर्ड" in d.get("text", "") for e, d in FakeBot.sent[n:])
        n = len(FakeBot.sent)
        await s1(msg("📦 स्टॉक / उधार"))
        assert not any("क्या देखना है" in d.get("text", "") for e, d in FakeBot.sent[n:])

        # Phase 2 jobs exist only on the Phase 2 bot
        assert "hisaab" in [j.name for j in a2.job_queue.jobs()]
        assert "hisaab" not in [j.name for j in a1.job_queue.jobs()]
        assert "evening" in [j.name for j in a1.job_queue.jobs()]
        for a in (a1, a2):
            await a.shutdown()

    asyncio.run(go())


def test_onboarding_on_phase2_bot_asks_for_stock(monkeypatch):
    db = DB(":memory:")
    _, a2 = two_apps(monkeypatch, db)

    async def go():
        await a2.initialize()
        s2 = lambda u: a2.process_update(Update.de_json(u, a2.bot))  # noqa: E731
        await s2(msg("/start"))
        assert any("हिसाब" in t for t in sent_to(OWNER))  # Phase 2 welcome text
        calls = []

        async def no_ai(*a, **k):
            calls.append(a)
            return {}
        monkeypatch.setattr(botmod.ai, "profile_business", no_ai)
        n = len(FakeBot.sent)
        for u in [cb("consent:yes"), msg("श्याम मसाला"), cb("bt:masala"), cb("own:woman"), cb("area:village")]:
            await s2(u)
        texts = [str(d.get("text") or "") for e, d in FakeBot.sent[n:]]
        assert any("अभी आपके पास कौन-सा माल" in t for t in texts)
        assert any("1/4" in t for t in texts) and any("4/4" in t for t in texts)
        # the Hisaab bot never asks Grahak questions and never searches for buyers
        for bad in ("माल कौन खरीदता", "कितनी दूर", "ज़्यादा माल बना", "ग्राहक ढूँढ रहे", "लोकेशन"):
            assert not any(bad in t for t in texts), bad
        assert not calls  # no AI profile call: sign-up is instant
        b = db.get_business(OWNER)
        assert b["owner_gender"] == "woman" and b["area_type"] == "village" and b["capacity"] is None
        await s2(msg("हल्दी 40 पैकेट, मिर्च 25 पैकेट"))  # opening mode is already on
        await s2(cb("en:save"))
        assert {i["name"] for i in ledger.stock_list(db, OWNER)} == {"हल्दी", "मिर्च"}
        await a2.shutdown()

    asyncio.run(go())


def test_hisaab_signup_then_grahak_bot_asks_only_buyer_questions(monkeypatch):
    db = DB(":memory:")
    a1, a2 = two_apps(monkeypatch, db)

    async def no_refresh(*a, **k):
        return {"added": 0}
    monkeypatch.setattr(botmod.services, "refresh_pool", no_refresh)

    async def go():
        for a in (a1, a2):
            await a.initialize()
        s1 = lambda u: a1.process_update(Update.de_json(u, a1.bot))  # noqa: E731
        s2 = lambda u: a2.process_update(Update.de_json(u, a2.bot))  # noqa: E731
        for u in [msg("/start"), cb("consent:yes"), msg("श्याम मसाला"), cb("bt:masala"), cb("own:man"),
                  cb("area:town")]:
            await s2(u)
        assert botmod.services.needs_buyer_setup(db.get_business(OWNER))
        n = len(FakeBot.sent)
        await s1(msg("/start"))  # Grahak bot: no consent, name or type again, straight to the buyer questions
        for u in [msg("हल्दी, मिर्च"), msg("Deoria"), cb("by:done"), cb("rad:25"), cb("cap:some")]:
            await s1(u)
        texts = [str(d.get("text") or "") for e, d in FakeBot.sent[n:]]
        assert any("पहले से जुड़ा" in t for t in texts) and any("1/4" in t for t in texts)
        assert not any("व्यापार / दुकान / यूनिट का नाम" in t or "काम कौन चलाता" in t for t in texts)
        b = db.get_business(OWNER)
        assert b["biz_name"] == "श्याम मसाला" and b["radius_km"] == 25 and b["capacity"] == "some"
        assert b["owner_gender"] == "man" and b["area_type"] == "town" and b["lat"] is not None
        assert not botmod.services.needs_buyer_setup(b)
        n = len(FakeBot.sent)
        await s2(msg("/start"))  # back in the Hisaab bot nothing is asked again
        assert any("आपका स्वागत है" in str(d.get("text")) for e, d in FakeBot.sent[n:])
        for a in (a1, a2):
            await a.shutdown()

    asyncio.run(go())


def test_apps_from_settings(monkeypatch):
    cls = botmod.settings.__class__
    built = []
    monkeypatch.setattr(botmod, "build_app", lambda p, t: built.append((p, t)) or (p, t))
    monkeypatch.setattr(cls, "telegram_token_phase1", property(lambda s: "111:A"))
    monkeypatch.setattr(cls, "telegram_token_phase2", property(lambda s: "222:B"))
    assert botmod.apps_from_settings() == [("1", "111:A"), ("2", "222:B")]
    assert botmod.apps_from_settings("2") == [("2", "222:B")]
    monkeypatch.setattr(cls, "telegram_token_phase1", property(lambda s: ""))
    monkeypatch.setattr(cls, "telegram_token_phase2", property(lambda s: ""))
    monkeypatch.setattr(cls, "telegram_token", property(lambda s: "999:C"))
    assert botmod.apps_from_settings() == [("all", "999:C")]


# ------------------------------------------------------------------ OpenAI request format (no network)
class FakeOpenAI:
    def __init__(self, reply: str, finish="stop"):
        self.calls = []
        self.reply, self.finish = reply, finish
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kw):
        self.calls.append(kw)
        m = SimpleNamespace(content=self.reply, refusal=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=m, finish_reason=self.finish)])


def _use(monkeypatch, fake):
    cls = ai.settings.__class__
    monkeypatch.setattr(cls, "llm_provider", property(lambda s: "openai"))
    monkeypatch.setattr(cls, "openai_key", property(lambda s: "sk-test"))
    monkeypatch.setattr(cls, "llm_model", property(lambda s: "gpt-5-mini"))
    monkeypatch.setattr(ai, "_client", fake)


def test_openai_structured_entries_request(monkeypatch):
    fake = FakeOpenAI(json.dumps({"entries": [
        {"kind": "udhaar_given", "item": "", "qty": 0, "unit": "", "party": "रमेश", "amount": 2000, "days": 30}]}))
    _use(monkeypatch, fake)
    got = asyncio.run(ai.parse_entries("Ramesh ko do hazaar udhaar, tees din"))
    assert got == [{"kind": "udhaar_given", "item": None, "qty": None, "unit": None, "party": "रमेश",
                    "amount": 2000, "days": 30}]
    kw = fake.calls[0]
    assert kw["model"] == "gpt-5-mini" and kw["messages"][0]["role"] == "system"
    rf = kw["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"] is ai.ENTRIES_SCHEMA and kw["max_completion_tokens"] > 1500


def test_openai_image_request_and_truncation_fallback(monkeypatch):
    fake = FakeOpenAI(json.dumps({"is_business_sign": True, "name": "Laxmi Sweets", "phones": ["9415012345"],
                                  "buyer_type": "sweets", "address": ""}))
    _use(monkeypatch, fake)
    out = asyncio.run(ai.read_signboard("QUJD", "image/jpeg"))
    assert out["name"] == "Laxmi Sweets"
    parts = fake.calls[0]["messages"][1]["content"]
    assert parts[0] == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,QUJD"}}
    # a cut-off reply is never trusted: the pitch falls back to the Hindi template
    _use(monkeypatch, FakeOpenAI("नमस्ते", finish="length"))
    b = {"biz_name": "श्याम", "town": "Deoria", "products": "हल्दी", "profile": {}}
    assert "दोबारा मैसेज नहीं" in asyncio.run(ai.write_pitch(b, "kirana", "Gupta"))
