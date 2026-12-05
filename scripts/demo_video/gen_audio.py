"""Generate the demo video's narration (English) and the caller's microphone clip (Hindi) with Gemini TTS.

Writes into this folder: n01.wav ... (24 kHz mono), narration.json (durations), mic.wav (48 kHz, for Chrome's fake mic).
Uses GEMINI_API_KEY from the environment, else Vertex AI with the gcloud user token.
"""
import audioop
import base64
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

from google import genai
from google.genai import types

HERE = Path(__file__).parent
PROJECT = "samanvaya-navapur-6659"

NARRATION = {
    "n01": "In Indian cities, one street problem often needs several departments: drainage, electricity, roads. "
           "Each works alone, and residents repeat the same complaint again and again. Samanvaya changes that.",
    "n02": "Samanvaya is a coordination platform powered by Google Gemini. Eight roles share one record for every problem: "
           "citizens, field staff, supervisors, contractors, the command centre and administrators.",
    "n03": "Asha is a resident. She can use any of twenty-three Indian languages, and report twenty-nine kinds of civic problem, "
           "from blocked drains to stray animals and illegal construction.",
    "n04": "She switches to Hindi and starts a voice call. This is a live, two-way conversation with Gemini Live, "
           "and her phone shares its location. Listen.",
    "n05": "Gemini understood her in Hindi, placed the problem using her phone's location, and read the report back. "
           "It found a matching open report nearby, so when she said yes, she was added to it instead of creating a duplicate.",
    "n06": "One message can need many teams. A dead traffic signal, an open manhole and stray dogs become work for "
           "water and sewerage and public health, and a request forwarded to the traffic police.",
    "n07": "The same assistant knows who is asking. Ravi, a field employee, asks what he has to do today, "
           "and gets his own jobs, most urgent first.",
    "n08": "In the command centre, officials see the whole city on one map, merge duplicate reports and track every deadline. "
           "Work is closed only with photo proof and a supervisor's approval.",
    "n09": "Gemini can act only through fifteen controlled tools. Each call is checked, limited by role and logged. "
           "Samanvaya runs on Google Cloud Run, with Cloud SQL and Gemini on Vertex AI.",
    "n10": "Samanvaya. One city. One connected intelligence.",
}
STYLE = ""
CALLER = {
    "c_report": "नमस्ते। यहाँ मेरे सामने सड़क पर बहुत पानी भर गया है, और बिजली का खंभा चिंगारी दे रहा है। कृपया किसी को भेजिए।",
    "c_yes": "हाँ, कृपया शिकायत दर्ज कर दीजिए।",
}
MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]


def clients():
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        yield "api-key", genai.Client(api_key=key, http_options={"api_version": "v1beta"})
    from google.oauth2.credentials import Credentials
    tok = subprocess.run("gcloud auth print-access-token", shell=True, capture_output=True, text=True).stdout.strip()
    yield "vertex", genai.Client(vertexai=True, project=PROJECT, location="global", credentials=Credentials(tok))


def tts(text: str, voice: str) -> bytes:
    for how, c in clients():
        for m in MODELS:
            try:
                r = c.models.generate_content(model=m, contents=text, config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"], speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)))))
                d = r.candidates[0].content.parts[0].inline_data.data
                print(f"   via {how} {m}")
                return d if isinstance(d, bytes) else base64.b64decode(d)
            except Exception as e:  # noqa: BLE001
                print(f"   {how} {m} failed: {type(e).__name__}: {str(e)[:100]}")
    raise SystemExit("TTS unavailable")


def write(path: Path, pcm: bytes, rate: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)


def main() -> None:
    only = set(sys.argv[1:])
    durations = json.loads((HERE / "narration.json").read_text()) if (HERE / "narration.json").exists() else {}
    for k, text in NARRATION.items():
        if (only and k not in only) or (not only and (HERE / f"{k}.wav").exists()):
            continue
        print(k)
        pcm = tts(STYLE + text, "Charon")
        write(HERE / f"{k}.wav", pcm, 24000)
        durations[k] = round(len(pcm) / 48000, 2)
    (HERE / "narration.json").write_text(json.dumps(durations, indent=1))
    if not (HERE / "mic.wav").exists() or "mic" in only:
        parts = {}
        for k, text in CALLER.items():
            print(k)
            pcm = tts(text, "Aoede")
            parts[k], _ = audioop.ratecv(pcm, 2, 1, 24000, 48000, None)
        sil = lambda s: bytes(int(48000 * s) * 2)  # noqa: E731
        # 4 s quiet (greeting), the report, a long pause while Gemini drafts and reads back, then "yes", then quiet.
        mic = sil(4) + parts["c_report"] + sil(26) + parts["c_yes"] + sil(90)
        write(HERE / "mic.wav", mic, 48000)
        info = {"report_s": round(len(parts["c_report"]) / 96000, 2), "yes_at_s": round(4 + len(parts["c_report"]) / 96000 + 26, 2)}
        (HERE / "mic.json").write_text(json.dumps(info))
        print("mic", info)
    print(json.dumps(durations), "total", round(sum(durations.values()), 1), "s")


if __name__ == "__main__":
    main()
