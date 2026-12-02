"""Live Gemini checks: staff assistant lists own work (chat + voice), caller location used during a call, new issue types.

    backend\\.venv\\Scripts\\python scripts\\voice_test\\live_roles_location_test.py
"""
import asyncio
import json
import time

import httpx
import websockets

import os

# Local by default; against Cloud Run: $env:SAMANVAYA_HOST = "samanvaya-348635731675.asia-south1.run.app"
BASE = os.environ.get("SAMANVAYA_HOST", "127.0.0.1:8000")
SECURE = not BASE.startswith(("127.", "localhost"))
c = httpx.Client(base_url=f"{'https' if SECURE else 'http'}://{BASE}", timeout=240)


def login(email):
    return c.post("/api/auth/login", json={"email": email, "password": "demo1234"}).json()["access_token"]


def chat(tok, text, lang="en"):
    h = {"Authorization": f"Bearer {tok}"}
    conv = c.post("/api/assistant/conversations", json={"language": lang}, headers=h).json()
    m = c.post(f"/api/assistant/conversations/{conv['id']}/messages", json={"text": text}, headers=h).json()["message"]
    p = m["payload"]
    return {"provider": p.get("provider_label"), "tools": [t["tool"] for t in p.get("tool_trace", [])],
            "draft": {k: p["draft"].get(k) for k in ("categories", "priority", "location_text")} | {
                "teams": [(w["department_code"], w.get("external")) for w in p["draft"]["planned_work_orders"]]} if p.get("draft") else None,
            "text": m["content"][:420]}


async def voice(tok, steps, lang="en"):
    """steps: list of ("location", (lat, lng, acc)) or ("text", "...")"""
    out = {"events": [], "assistant": [], "tools": []}
    async with websockets.connect(f"{'wss' if SECURE else 'ws'}://{BASE}/api/voice/live?token={tok}&language={lang}", max_size=None) as ws:
        async def listen():
            async for m in ws:
                if isinstance(m, bytes):
                    continue
                ev = json.loads(m)
                out["events"].append(ev["type"])
                if ev["type"] == "assistant":
                    out["assistant"].append(ev["text"])
                elif ev["type"] == "tool" and ev["status"] != "running":
                    out["tools"].append((ev["name"], ev["status"], ev.get("result")))
                elif ev["type"] in ("location_ack", "error", "ready"):
                    out.setdefault(ev["type"], ev)
        task = asyncio.create_task(listen())

        async def mic():  # a real microphone streams silence between phrases
            while True:
                await ws.send(bytes(640))
                await asyncio.sleep(0.02)
        mtask = asyncio.create_task(mic())
        await asyncio.sleep(4)
        for kind, val in steps:
            if kind == "location":
                await ws.send(json.dumps({"type": "location", "lat": val[0], "lng": val[1], "accuracy": val[2]}))
                await asyncio.sleep(1.5)
            else:
                n = len(out["events"])
                await ws.send(json.dumps({"type": "text", "text": val}))
                t0 = time.time()
                while time.time() - t0 < 45:
                    await asyncio.sleep(0.5)
                    if out["events"][n:].count("turn_complete") >= (2 if "tool" in out["events"][n:] else 1) and time.time() - t0 > 6:
                        break
        mtask.cancel()
        task.cancel()
    out["said"] = " ".join(out.pop("assistant"))[:600]
    out.pop("events")
    return out


async def main():
    ravi = login("ravi.kumar@samanvaya.demo")
    print("\n1a) FIELD EMPLOYEE, text chat: 'What are my complaints?'")
    print(json.dumps(chat(ravi, "What are my complaints?"), indent=1, ensure_ascii=False))
    print("\n1b) FIELD EMPLOYEE, voice call: 'What do I have to do today?'")
    print(json.dumps(await voice(ravi, [("text", "What do I have to do today?")]), indent=1, ensure_ascii=False))

    fatima = login("fatima.shaikh@example.demo")
    print("\n2) CITIZEN voice call shares location near the Hanuman temple, says 'the drain right here is blocked'")
    print(json.dumps(await voice(fatima, [("location", (17.4216, 78.4442, 20)),
                                          ("text", "The drain right here in front of me is completely blocked and smells.")]),
                     indent=1, ensure_ascii=False))

    print("\n3) CITIZEN voice call from OUTSIDE the city (real-world coordinates)")
    print(json.dumps(await voice(login("john.mathew@example.demo"), [("location", (12.9716, 77.5946, 15)),
                                                                     ("text", "There is garbage piled up right here.")]),
                     indent=1, ensure_ascii=False))

    asha = login("asha.reddy@samanvaya.demo")
    print("\n4) NEW ISSUE TYPES (text chat): stray dogs + open manhole + traffic signal")
    print(json.dumps(chat(asha, "Near Lakshmi Nagar main road the traffic signal is dead, a manhole is open and stray dogs are attacking people"),
                     indent=1, ensure_ascii=False))


asyncio.run(main())
