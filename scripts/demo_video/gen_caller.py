"""Build mic.wav (48 kHz) for Chrome's fake microphone: a Hindi caller, each phrase verified by transcription."""
import audioop
import base64
import json
import subprocess
import wave
from pathlib import Path

from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials

HERE = Path(__file__).parent
tok = subprocess.run("gcloud auth print-access-token", shell=True, capture_output=True, text=True).stdout.strip()
c = genai.Client(vertexai=True, project="samanvaya-navapur-6659", location="global", credentials=Credentials(tok))

PHRASES = {
    "c_report": ("नमस्ते। यहाँ मेरे सामने सड़क पर बहुत पानी भर गया है, और बिजली का खंभा चिंगारी दे रहा है। कृपया किसी को भेजिए।",
                 ["पानी", "खंभा"]),
    "c_yes": ("हाँ, कृपया शिकायत दर्ज कर दीजिए।", ["दर्ज"]),
}
PROMPTS = ["{t}", "Speak exactly these Hindi words, nothing else: {t}", "TTS the following text verbatim.\n{t}"]


def tts(text: str) -> bytes:
    r = c.models.generate_content(model="gemini-3.8-flash-tts", contents=text, config=types.GenerateContentConfig(
        response_modalities=["AUDIO"], speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")))))
    d = r.candidates[0].content.parts[0].inline_data.data
    return d if isinstance(d, bytes) else base64.b64decode(d)


def wav_bytes(pcm: bytes, rate: int) -> bytes:
    import io
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
    return b.getvalue()


def heard(pcm: bytes) -> str:
    r = c.models.generate_content(model="gemini-3.8-flash", contents=[
        types.Part.from_bytes(data=wav_bytes(pcm, 24000), mime_type="audio/wav"),
        "Transcribe this audio verbatim in its original script. Output only the words spoken."])
    return (r.text or "").strip()


parts = {}
for k, (text, must) in PHRASES.items():
    for attempt in range(6):
        pcm = tts(PROMPTS[attempt % len(PROMPTS)].format(t=text))
        said = heard(pcm)
        ok = all(m in said for m in must) and len(said) < len(text) * 1.4 and not said.lower().startswith(("speak", "tts"))
        print(k, attempt, "OK" if ok else "retry", "|", said)
        if ok:
            parts[k], _ = audioop.ratecv(pcm, 2, 1, 24000, 48000, None)
            break
    else:
        raise SystemExit(f"could not get a clean reading for {k}")

sil = lambda s: bytes(int(48000 * s) * 2)  # noqa: E731
mic = sil(4) + parts["c_report"] + sil(26) + parts["c_yes"] + sil(90)
with wave.open(str(HERE / "mic.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(mic)
info = {"report_s": round(len(parts["c_report"]) / 96000, 2), "yes_at_s": round(4 + len(parts["c_report"]) / 96000 + 26, 2)}
(HERE / "mic.json").write_text(json.dumps(info))
print("mic", info)
