import asyncio

from vyapar import health


def test_health_page_get_head_and_bad_clients():
    async def go():
        server = await health.start(["@bot1", "@bot2"], port=18765)
        assert server is not None

        async def ask(raw: bytes) -> bytes:
            r, w = await asyncio.open_connection("127.0.0.1", 18765)
            w.write(raw)
            await w.drain()
            data = await asyncio.wait_for(r.read(), 5)
            w.close()
            return data

        got = await ask(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        assert got.startswith(b"HTTP/1.1 200") and b"Vyapar Sahayak is running" in got and b"@bot1" in got
        head = await ask(b"HEAD / HTTP/1.1\r\nHost: x\r\n\r\n")  # UptimeRobot often uses HEAD
        assert head.startswith(b"HTTP/1.1 200") and b"Vyapar Sahayak is running" not in head
        assert (await ask(b"POST / HTTP/1.1\r\n\r\n")).startswith(b"HTTP/1.1 405")
        await ask(b"\x00\xff garbage\r\n\r\n")  # a bad client must not kill the server
        assert (await ask(b"GET /anything HTTP/1.1\r\n\r\n")).startswith(b"HTTP/1.1 200")
        server.close()
        assert await health.start(["x"], port=0) is None  # no PORT (laptop): no server

    asyncio.run(go())



def test_keep_awake_pings_own_url(monkeypatch):
    import httpx

    hits = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            hits.append(url)
            if len(hits) == 2:
                raise httpx.ConnectError("boom")  # a failed ping must not stop the loop
            return type("R", (), {"status_code": 200})()

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)

    async def go():
        task = asyncio.create_task(health.keep_awake("https://x.onrender.com/", every_s=0.02))
        await asyncio.sleep(0.2)
        task.cancel()

    asyncio.run(go())
    assert len(hits) >= 3 and set(hits) == {"https://x.onrender.com/"}
