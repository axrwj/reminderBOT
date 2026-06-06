import asyncio
from aiohttp_socks import ProxyConnector
from aiohttp import ClientSession

PROXY_URL = "socks5://127.0.0.1:2080"

async def check():
    connector = ProxyConnector.from_url(PROXY_URL)
    async with ClientSession(connector=connector) as session:
        try:
            async with session.get("https://api.telegram.org", timeout=10) as resp:
                print(f"✅ Прокси работает! Статус: {resp.status}")
        except Exception as e:
            print(f"❌ Прокси не работает: {e}")

asyncio.run(check())