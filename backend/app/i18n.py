"""Supported languages: English + the 22 languages of the Eighth Schedule of the Constitution of India.

code -> (English name, native name, BCP-47 tag for speech, script, right-to-left)
Keep in sync with frontend/src/lib/languages.ts (generated from this list by scripts/translate_locales.py).
"""
import json
from functools import lru_cache
from pathlib import Path

LANGUAGES: dict[str, tuple[str, str, str, str, bool]] = {
    "en": ("English", "English", "en-IN", "Latin", False),
    "as": ("Assamese", "অসমীয়া", "as-IN", "Bengali-Assamese", False),
    "bn": ("Bengali", "বাংলা", "bn-IN", "Bengali-Assamese", False),
    "brx": ("Bodo", "बड़ो", "brx-IN", "Devanagari", False),
    "doi": ("Dogri", "डोगरी", "doi-IN", "Devanagari", False),
    "gu": ("Gujarati", "ગુજરાતી", "gu-IN", "Gujarati", False),
    "hi": ("Hindi", "हिन्दी", "hi-IN", "Devanagari", False),
    "kn": ("Kannada", "ಕನ್ನಡ", "kn-IN", "Kannada", False),
    "ks": ("Kashmiri", "کٲشُر", "ks-IN", "Perso-Arabic", True),
    "kok": ("Konkani", "कोंकणी", "kok-IN", "Devanagari", False),
    "mai": ("Maithili", "मैथिली", "mai-IN", "Devanagari", False),
    "ml": ("Malayalam", "മലയാളം", "ml-IN", "Malayalam", False),
    "mni": ("Manipuri (Meitei)", "ꯃꯩꯇꯩꯂꯣꯟ", "mni-IN", "Meetei Mayek", False),
    "mr": ("Marathi", "मराठी", "mr-IN", "Devanagari", False),
    "ne": ("Nepali", "नेपाली", "ne-IN", "Devanagari", False),
    "or": ("Odia", "ଓଡ଼ିଆ", "or-IN", "Odia", False),
    "pa": ("Punjabi", "ਪੰਜਾਬੀ", "pa-IN", "Gurmukhi", False),
    "sa": ("Sanskrit", "संस्कृतम्", "sa-IN", "Devanagari", False),
    "sat": ("Santali", "ᱥᱟᱱᱛᱟᱲᱤ", "sat-IN", "Ol Chiki", False),
    "sd": ("Sindhi", "سنڌي", "sd-IN", "Perso-Arabic", True),
    "ta": ("Tamil", "தமிழ்", "ta-IN", "Tamil", False),
    "te": ("Telugu", "తెలుగు", "te-IN", "Telugu", False),
    "ur": ("Urdu", "اردو", "ur-IN", "Perso-Arabic", True),
}
CODES = set(LANGUAGES)

# Unicode block -> language guess used by the offline demo engine (Gemini detects language itself).
SCRIPT_RANGES = [
    ((0x0980, 0x09FF), "bn"), ((0x0A00, 0x0A7F), "pa"), ((0x0A80, 0x0AFF), "gu"), ((0x0B00, 0x0B7F), "or"),
    ((0x0B80, 0x0BFF), "ta"), ((0x0C00, 0x0C7F), "te"), ((0x0C80, 0x0CFF), "kn"), ((0x0D00, 0x0D7F), "ml"),
    ((0x1C50, 0x1C7F), "sat"), ((0xABC0, 0xABFF), "mni"), ((0x0600, 0x06FF), "ur"), ((0x0900, 0x097F), "hi"),
]


def name(code: str) -> str:
    return LANGUAGES.get(code, LANGUAGES["en"])[0]


def detect_script_language(text: str, preferred: str = "en") -> str:
    """Guess a language from the script. Shared scripts (Devanagari, Bengali, Perso-Arabic) keep the user's
    chosen language when it uses the same script, e.g. Marathi stays Marathi rather than becoming Hindi."""
    for ch in text:
        cp = ord(ch)
        for (lo, hi), guess in SCRIPT_RANGES:
            if lo <= cp <= hi:
                if preferred in LANGUAGES and LANGUAGES[preferred][3] == LANGUAGES[guess][3]:
                    return preferred
                return guess
    return "en" if preferred not in LANGUAGES or LANGUAGES[preferred][3] != "Latin" else preferred


@lru_cache
def assistant_strings() -> dict[str, dict[str, str]]:
    """Fixed assistant replies per language (English, Hindi, Telugu hand-written; others machine-translated)."""
    path = Path(__file__).parent / "ai" / "locales.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
