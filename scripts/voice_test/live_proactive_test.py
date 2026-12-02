"""During a live voice call, a field team starts work on the caller's report; the assistant should tell them unprompted.

    backend\\.venv\\Scripts\\python scripts\\voice_test\\live_proactive_test.py INC-2026-00023
"""
import asyncio
import json
import sys
import time

import httpx
import websockets

BASE = "127.0.0.1:8000"


def login(c: httpx.Client, email: str) -> dict:
    return {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": email, "password": "demo1234"}).json()["access_token"]}


async def main(ref: str):
    c = httpx.Client(base_url=f"http://{BASE}", timeout=60)
    caller = login(c, "gurpreet.singh@example.demo")
    sup, worker = login(c, "meena.joshi@samanvaya.demo"), login(c, "suresh.babu@samanvaya.demo")
    inc = c.get(f"/api/incidents/{ref}", headers=sup).json()
    wo = next(w for w in inc["work_orders"] if w["status"] in ("created", "assigned"))
    token = caller["Authorization"].split()[1]
    events, audio = [], 0
    async with websockets.connect(f"ws://{BASE}/api/voice/live?token={token}&language=hi", max_size=None) as ws:
        async def listen():
            nonlocal audio
            async for m in ws:
                if isinstance(m, bytes):
                    audio += len(m)
                else:
                    ev = json.loads(m)
                    events.append((time.perf_counter(), ev))
                    if ev["type"] in ("notice", "assistant", "ready"):
                        print(f"  [{ev['type']}] {ev.get('text') or ev.get('label')}")
        task = asyncio.create_task(listen())

        async def mic_silence():  # a real microphone streams continuously, even in silence
            while True:
                await ws.send(bytes(640))
                await asyncio.sleep(0.02)
        mic = asyncio.create_task(mic_silence())
        await asyncio.sleep(6)
        worker_id = c.get("/api/auth/me", headers=worker).json()["id"]
        print(f"-- supervisor assigns {wo['ref']}, field worker starts it --")
        t0 = time.perf_counter()
        c.post(f"/api/work-orders/{wo['id']}/assign", json={"assignee_ids": [worker_id]}, headers=sup).raise_for_status()
        c.post(f"/api/work-orders/{wo['id']}/actions/start", json={}, headers=worker).raise_for_status()
        audio_before = audio
        await asyncio.sleep(15)
        notice = [e for at, e in events if at >= t0 and e["type"] == "notice"]
        spoke = [e["text"] for at, e in events if at >= t0 and e["type"] == "assistant"]
        print("\nRESULT:", json.dumps({"notice_received": bool(notice), "assistant_spoke_after_update": bool(spoke),
                                       "spoken_audio_s": round((audio - audio_before) / 48000, 1),
                                       "said": " ".join(spoke)[:300]}, ensure_ascii=False, indent=1))
        mic.cancel()
        task.cancel()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "INC-2026-00023"))
