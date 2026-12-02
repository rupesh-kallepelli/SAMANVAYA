"""Generate caller speech clips (16 kHz, 16-bit mono PCM WAV) with Gemini TTS for live-voice testing.

    backend\\.venv\\Scripts\\python scripts\\voice_test\\make_clips.py   (needs GEMINI_API_KEY)
"""
import audioop
import base64
import sys
import wave
from pathlib import Path

from google import genai
from google.genai import types

OUT = Path(__file__).parent / "clips"
CLIPS = {
    "report_en": "There is heavy waterlogging near my street. The drainage is blocked and the streetlight is not working.",
    "yes_en": "Yes, please submit it.",
    "question_en": "How long does it usually take to repair a streetlight, and what happens if it is not fixed in time? Please explain in detail.",
    "barge_en": "Wait, stop. What is the status of my complaint?",
    "report_hi": "हमारी गली में बहुत पानी भर गया है और नाली जाम है। स्ट्रीट लाइट भी काम नहीं कर रही।",
    "yes_hi": "हाँ, भेज दीजिए।",
    "report_ta": "எங்கள் தெருவில் நிறைய தண்ணீர் தேங்கியுள்ளது, வடிகால் அடைபட்டுள்ளது.",
}
TTS_MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    client = genai.Client(http_options={"api_version": "v1beta"})
    only = set(sys.argv[1:])
    for name, text in CLIPS.items():
        if only and name not in only:
            continue
        path = OUT / f"{name}.wav"
        if path.exists():
            continue
        for model in TTS_MODELS:
            try:
                r = client.models.generate_content(model=model, contents=text,
                    config=types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Puck")))))
                data = r.candidates[0].content.parts[0].inline_data.data
                raw = data if isinstance(data, bytes) else base64.b64decode(data)
                pcm16k, _ = audioop.ratecv(raw, 2, 1, 24000, 16000, None)
                with wave.open(str(path), "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm16k)
                print(f"{name}: {len(pcm16k) / 32000:.1f}s via {model}")
                break
            except Exception as e:  # noqa: BLE001
                print(f"{name}: {model} failed: {type(e).__name__}: {str(e)[:120]}")


if __name__ == "__main__":
    main()
