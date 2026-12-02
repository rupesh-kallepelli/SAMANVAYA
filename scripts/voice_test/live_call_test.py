"""End-to-end test of the real-time voice assistant with real speech audio.

Streams pre-recorded caller speech (16 kHz PCM) into /api/voice/live in real time, exactly like a browser
microphone, and checks: live captions, tool calls (prepare/submit report), spoken audio coming back, barge-in,
and response latency. Run with the backend up:

    backend\\.venv\\Scripts\\python scripts\\voice_test\\live_call_test.py [en|hi]
"""
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

import httpx
import websockets

BASE = "127.0.0.1:8000"
CLIPS = Path(__file__).parent / "clips"
CHUNK = 640  # 20 ms of 16 kHz 16-bit mono


def pcm(name: str) -> bytes:
    with wave.open(str(CLIPS / f"{name}.wav")) as w:
        return w.readframes(w.getnframes())


class Call:
    def __init__(self, ws):
        self.ws = ws
        self.events: list[tuple[float, dict]] = []
        self.audio_bytes = 0
        self.first_audio_at: float | None = None
        self.turns = 0

    async def listen(self):
        async for msg in self.ws:
            now = time.perf_counter()
            if isinstance(msg, bytes):
                self.audio_bytes += len(msg)
                if self.first_audio_at is None:
                    self.first_audio_at = now
                continue
            ev = json.loads(msg)
            self.events.append((now, ev))
            t = ev["type"]
            if t in ("you", "assistant"):
                print(f"    [{t:9}] {ev['text']}")
            elif t == "tool":
                print(f"    [tool     ] {ev['name']} {ev['status']} {ev.get('result', '')}")
            elif t == "turn_complete":
                self.turns += 1
                print(f"    [turn done] (spoken audio so far: {self.audio_bytes / 48000:.1f}s)")
            else:
                print(f"    [{t:9}] {ev}")

    async def speak(self, name: str, trailing_silence: float = 1.2):
        data = pcm(name) + b"\x00" * int(32000 * trailing_silence)
        for i in range(0, len(data), CHUNK):
            await self.ws.send(data[i:i + CHUNK])
            await asyncio.sleep(0.02)  # real time, like a microphone

    async def speak_silence(self, seconds: float):
        frame = bytes(CHUNK)
        for _ in range(int(seconds / 0.02)):
            await self.ws.send(frame)
            await asyncio.sleep(0.02)

    def since(self, t0: float, kind: str, name: str | None = None):
        return [e for at, e in self.events if at >= t0 and e["type"] == kind and (name is None or e.get("name") == name)]

    async def wait_for(self, pred, timeout=40.0):
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            if pred():
                return True
            await asyncio.sleep(0.1)
        return False


async def main(lang: str):
    c = httpx.Client(base_url=f"http://{BASE}")
    who = {"en": "asha.reddy@samanvaya.demo", "hi": "gurpreet.singh@example.demo"}.get(lang, "asha.reddy@samanvaya.demo")
    tok = c.post("/api/auth/login", json={"email": who, "password": "demo1234"}).json()["access_token"]
    url = f"ws://{BASE}/api/voice/live?token={tok}&language={lang}"
    results = {}
    async with websockets.connect(url, max_size=None) as ws:
        call = Call(ws)
        listener = asyncio.create_task(call.listen())
        ok = await call.wait_for(lambda: call.since(0, "ready"), 30)
        print(f"ready: {ok} {call.since(0, 'ready')}")
        if not ok:
            print("errors:", call.since(0, "error"))
            return

        print(f"\n1) Caller reports the problem ({lang})")
        await asyncio.sleep(3)  # let any greeting finish
        await call.speak(f'report_{lang}', trailing_silence=0)
        t_end_speech = time.perf_counter()
        call.first_audio_at = None
        t0 = t_end_speech
        silence = asyncio.create_task(call.speak_silence(4.0))  # keep the mic stream going, like a real microphone
        await call.wait_for(lambda: call.first_audio_at is not None, 60)
        results["first_reply_latency_s"] = round(call.first_audio_at - t_end_speech, 2) if call.first_audio_at else None
        await call.wait_for(lambda: call.since(t0, "tool", "prepare_report") and len(call.since(t0, "turn_complete")) >= 2, 60)
        results["prepare_report_called"] = any(e["status"] == "ok" for e in call.since(t0, "tool", "prepare_report"))
        await asyncio.sleep(1)

        print("\n2) Caller says yes")
        t1 = time.perf_counter()
        await call.speak(f"yes_{lang}")
        await call.wait_for(lambda: call.since(t1, "tool", "submit_report") and len(call.since(t1, "turn_complete")) >= 2, 60)
        subs = call.since(t1, "tool", "submit_report")
        results["submitted"] = [e.get("result", {}).get("incident_ref") for e in subs if e["status"] == "ok"]

        if lang == "en":
            print("\n3) Barge-in: ask a long question, then interrupt while the assistant is talking")
            t2 = time.perf_counter()
            call.first_audio_at = None
            await call.speak("question_en", trailing_silence=0.8)
            await call.wait_for(lambda: call.first_audio_at is not None and call.first_audio_at > t2, 40)
            await asyncio.sleep(1.5)  # let it talk for a moment
            t_interrupt = time.perf_counter()
            await call.speak("barge_en")
            got = await call.wait_for(lambda: call.since(t_interrupt, "interrupted"), 15)
            ev_time = next((at for at, e in call.events if at >= t_interrupt and e["type"] == "interrupted"), None)
            results["interrupted"] = got
            results["interrupt_detect_s"] = round(ev_time - t_interrupt, 2) if ev_time else None
            await call.wait_for(lambda: call.since(t_interrupt, "turn_complete"), 40)
            results["status_tool_after_interrupt"] = bool(call.since(t_interrupt, "tool", "get_incident_timeline"))

        results["spoken_audio_seconds"] = round(call.audio_bytes / 48000, 1)
        await ws.send(json.dumps({"type": "end"}))
        listener.cancel()
    print("\nRESULTS:", json.dumps(results, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "en"))
