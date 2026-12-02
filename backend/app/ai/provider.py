"""Model-agnostic AI provider layer.

`GeminiProvider` talks to Google Gemini through the google-genai SDK (server-side key only).
`DemoProvider` is deterministic and rule-based; it is used when no key is configured and is always
labelled as "Demo mode" in the UI so it is never mistaken for real model output.
"""
from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field

from app.ai.schemas import ExtractedIssue, MessageAnalysis
from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict  # JSON schema


@dataclass
class ToolRunResult:
    text: str
    steps: int = 0
    calls: list[tuple[str, dict, dict]] = field(default_factory=list)


Executor = Callable[[str, dict], dict]


class AIProvider(ABC):
    name = "abstract"
    label = ""
    live = False

    @abstractmethod
    def analyze(self, text: str, language: str, context: dict) -> MessageAnalysis: ...

    @abstractmethod
    def run_tools(self, system: str, history: list[dict], user_text: str, tools: list[ToolSpec],
                  execute: Executor, context: dict, max_steps: int = 6) -> ToolRunResult: ...

    @abstractmethod
    def summarize(self, instruction: str, facts: dict, language: str = "en") -> str: ...

    def transcribe(self, data: bytes, mime: str, language: str) -> str:
        raise NotImplementedError("Server transcription needs Gemini. Use the browser microphone instead.")


# ====================================================================================== Gemini
class GeminiProvider(AIProvider):
    """Gemini via google-genai, with per-call timeouts, a model fallback chain and a cooldown for overloaded models.

    Overloaded (5xx/429) or retired (404) models are skipped for COOLDOWN seconds so one slow model can't stall
    every request. If every model fails, the caller falls back to the deterministic demo engine with a visible note.
    """

    name = "gemini"
    live = True
    COOLDOWN = 300

    def __init__(self, model: str, fallbacks: list[str] | None = None, timeout_s: int = 25):
        from app.ai.genai_client import make_client  # imported lazily so the app runs without the SDK configured

        self.client = make_client(timeout_ms=timeout_s * 1000, retries=1)
        self.models = list(dict.fromkeys([model, *(fallbacks or [])]))
        self.model = model  # model that answered most recently
        self._down: dict[str, float] = {}

    @property
    def label(self) -> str:  # type: ignore[override]
        return f"Google Gemini ({self.model})"

    def _candidates(self) -> list[str]:
        import time

        now = time.monotonic()
        up = [m for m in self.models if self._down.get(m, 0) <= now]
        return up or self.models  # if all are cooling down, try them all again

    def _generate(self, contents, config=None, pin: str | None = None):
        """Call generate_content on the first healthy model. `pin` keeps a multi-turn tool loop on one model."""
        import time

        from google.genai import errors

        last: Exception | None = None
        for m in ([pin] if pin else self._candidates()):
            try:
                resp = self.client.models.generate_content(model=m, contents=contents, config=config)
                self.model = m
                return resp, m
            except errors.APIError as e:
                code = getattr(e, "code", 0) or 0
                if code in (404, 429) or code >= 500:
                    log.warning("Gemini model %s unavailable (%s); trying next", m, code)
                    self._down[m] = time.monotonic() + self.COOLDOWN
                    last = e
                    continue
                raise
            except Exception as e:  # noqa: BLE001  (timeouts / network)
                log.warning("Gemini model %s failed (%s); trying next", m, e.__class__.__name__)
                self._down[m] = time.monotonic() + self.COOLDOWN
                last = e
        raise last or RuntimeError("No Gemini model available")

    def analyze(self, text: str, language: str, context: dict) -> MessageAnalysis:
        from google.genai import types

        prompt = (
            "You are the intake assistant of a municipal corporation. Analyse the user's message.\n"
            f"User role: {context.get('role')}. Preferred language: {_lang_name(language)} ({language}).\n"
            "The message may be in any Indian language, in its own script or romanised (e.g. Hinglish); understand it and "
            "report the ISO code of the language actually used. Write titles and issue descriptions in English.\n"
            "If the user is municipal STAFF or a CONTRACTOR asking about their own work (my tasks, my complaints, assigned "
            "issues, pending jobs, what next), use intent staff_action - not report_issue. Use report_issue for staff only "
            "when they explicitly report a new problem they found.\n"
            "Identify EVERY distinct civic issue (a single message can contain several), the location as described, "
            "whether they refer to their own home/street, the urgency and any safety hazard. "
            "Use priority 'critical' only for immediate danger to life (live wires, collapse, deep flooding with people "
            "at risk); 'high' for hazards or essential services down; 'medium' for normal faults; 'low' for minor issues. "
            "Do not invent a location. Also give the location in English/Latin script in location_english "
            "(translate words like 'near' and transliterate place names, e.g. 'Old Market bus stop'). If the message is a question about an existing complaint, use intent "
            "status_query. Questions about rules, timelines, fees or procedures are knowledge_question.\n\n"
            + (f"The assistant just asked: \"{context['awaiting_question']}\" Decide whether the message answers yes or no "
               "(field confirmation); if it describes a new or changed problem instead, use none.\n" if context.get("awaiting_question") else "")
            + f"Message: {text}"
        )
        resp, _ = self._generate(prompt, types.GenerateContentConfig(
            temperature=0.1, response_mime_type="application/json", response_schema=MessageAnalysis))
        if resp.parsed is not None:
            return resp.parsed  # type: ignore[return-value]
        return MessageAnalysis.model_validate_json(resp.text)

    def run_tools(self, system, history, user_text, tools, execute, context, max_steps=6) -> ToolRunResult:
        from google.genai import types

        decls = [types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
                 for t in tools]
        config = types.GenerateContentConfig(
            system_instruction=system, temperature=0.2,
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        contents: list = []
        for m in history[-10:]:
            contents.append(types.Content(role="user" if m["role"] == "user" else "model",
                                          parts=[types.Part.from_text(text=m["content"][:4000])]))
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))
        result = ToolRunResult(text="")
        pinned: str | None = None
        for step in range(max_steps):
            resp, pinned = self._generate(contents, config, pin=pinned)
            calls = resp.function_calls or []
            if not calls:
                result.text = (resp.text or "").strip()
                result.steps = step + 1
                return result
            contents.append(resp.candidates[0].content)
            parts = []
            for fc in calls:
                args = dict(fc.args or {})
                out = execute(fc.name, args)
                result.calls.append((fc.name, args, out))
                parts.append(types.Part.from_function_response(name=fc.name, response={"result": out}))
            contents.append(types.Content(role="user", parts=parts))
        result.text = "I gathered the information but could not finish the answer. Please try asking more specifically."
        result.steps = max_steps
        return result

    def summarize(self, instruction: str, facts: dict, language: str = "en") -> str:
        from google.genai import types

        prompt = (f"{instruction}\nRespond in language code '{language}'. Use only the facts below; do not add numbers "
                  f"that are not present. Facts (JSON):\n{json.dumps(facts, default=str)[:12000]}")
        resp, _ = self._generate(prompt, types.GenerateContentConfig(temperature=0.2))
        return (resp.text or "").strip()

    def transcribe(self, data: bytes, mime: str, language: str) -> str:
        from google.genai import types

        resp, _ = self._generate([types.Part.from_bytes(data=data, mime_type=mime),
                                  f"Transcribe this speech verbatim. Expected language code: {language}. Output only the transcript."])
        return (resp.text or "").strip()


# ====================================================================================== Demo
LEXICON: dict[str, list[str]] = {
    "drainage": ["drain", "drainage", "nala", "nallah", "gutter", "storm water", "नाली", "नाला", "కాలువ", "డ్రైనేజ్", "வடிகால்"],
    "waterlogging": ["waterlog", "water logging", "water-logging", "flooded", "flooding", "flood", "standing water",
                     "water accumulated", "जलभराव", "पानी भर", "నీరు నిలిచ", "వరద", "தண்ணீர் தேங்கி"],
    "streetlight": ["streetlight", "street light", "street-light", "lamp post", "lamppost", "light is not working",
                    "light not working", "lights are off", "स्ट्रीट लाइट", "बत्ती", "వీధి దీపం", "వీధి లైట్", "தெரு விளக்கு"],
    "fallen_pole": ["pole fell", "pole has fallen", "fallen pole", "leaning pole", "electric pole", "पोल गिर", "खंभा", "స్తంభం"],
    "road_damage": ["pothole", "road damage", "damaged road", "broken road", "road is broken", "crater", "गड्ढा", "గుంత", "பள்ளம்"],
    "footpath": ["footpath", "sidewalk", "pavement", "kerb", "curb", "फुटपाथ", "ఫుట్‌పాత్"],
    "tree_fall": ["tree fell", "fallen tree", "tree has fallen", "branch fell", "पेड़ गिर", "చెట్టు పడి", "மரம் விழு"],
    "water_supply": ["no water", "water supply", "pipe leak", "pipeline", "leaking pipe", "low pressure", "पानी नहीं",
                     "నీటి సరఫరా", "నీళ్లు రావడం లేదు", "தண்ணீர் வரவில்லை"],
    "water_quality": ["dirty water", "muddy water", "water is muddy", "water is dirty", "muddy", "contaminat", "smelly water", "water smells", "yellow water", "brown water",
                      "गंदा पानी", "मटमैला", "మురికి నీరు", "கலங்கிய தண்ணீர்"],
    "sewerage": ["sewage", "sewer", "manhole overflow", "overflowing manhole", "सीवर", "మురుగు", "கழிவுநீர்"],
    "open_manhole": ["open manhole", "manhole is open", "manhole cover", "broken manhole", "uncovered manhole",
                     "खुला मैनहोल", "మ్యాన్‌హోల్ తెరిచి"],
    "garbage": ["garbage", "trash", "rubbish", "bin is full", "overflowing bin", "not collected", "कचरा", "కుప్ప", "చెత్త", "குப்பை"],
    "illegal_dumping": ["dumped", "dumping", "debris", "construction waste", "मलबा", "డెబ్రిస్"],
    "burning_waste": ["burning garbage", "burning waste", "burning plastic", "garbage fire", "smoke from burning",
                      "कचरा जल", "చెత్త కాల్చ"],
    "public_health": ["public health", "unhygienic", "fogging", "स्वच्छता"],
    "mosquito": ["mosquito", "dengue", "malaria", "मच्छर", "దోమ", "கொசு"],
    "stray_animals": ["stray dog", "stray dogs", "dog bite", "dogs are", "stray cattle", "cows on the road", "monkey",
                      "आवारा कुत्ते", "कुत्ते", "కుక్కలు", "நாய்"],
    "dead_animal": ["dead animal", "dead dog", "dead cow", "carcass", "मरा हुआ", "చనిపోయిన"],
    "public_toilet": ["public toilet", "toilet", "urinal", "शौचालय", "మరుగుదొడ్డి", "கழிப்பறை"],
    "noise": ["noise", "loudspeaker", "loud music", "शोर", "శబ్దం"],
    "air_pollution": ["dust", "air pollution", "smoke", "धूल", "धुआं", "దుమ్ము"],
    "park": ["playground", "swing", "slide is broken", "park bench", "park is dirty", "park light", "in the park", "park gate is broken",
             "पार्क में", "పార్క్‌లో", "பூங்காவில்"],
    "encroachment": ["encroach", "blocking the road", "अतिक्रमण", "ఆక్రమణ"],
    "illegal_construction": ["illegal construction", "unauthorised construction", "unauthorized construction",
                             "building without permission", "अवैध निर्माण", "అక్రమ నిర్మాణం"],
    "unsafe_building": ["building is cracked", "cracks in the building", "building may collapse", "dangerous building",
                        "old building", "wall may fall", "जर्जर", "शिथिल इमारत", "కూలిపోయే"],
    "street_vendor": ["vendor", "hawker", "cart on footpath", "ठेले", "రోడ్డు వ్యాపారులు"],
    "traffic_signal": ["traffic signal", "traffic light", "signal not working", "ट्रैफिक सिग्नल", "సిగ్నల్"],
    "power_outage": ["power cut", "no electricity", "no power", "power outage", "transformer", "बिजली नहीं", "बिजली कटौती",
                     "కరెంట్ లేదు", "மின்சாரம் இல்லை"],
}
# A specific match makes the generic one redundant (e.g. "open manhole" is not also a sewer overflow).
SUPPRESS = {"illegal_dumping": ["garbage"], "burning_waste": ["garbage", "air_pollution"], "mosquito": ["public_health"],
            "stray_animals": ["public_health"], "dead_animal": ["public_health", "stray_animals"], "water_quality": ["water_supply"],
            "open_manhole": ["sewerage"], "illegal_construction": ["encroachment"], "fallen_pole": ["streetlight"],
            "footpath": ["road_damage"], "street_vendor": ["encroachment"], "public_toilet": ["public_health"]}
ISSUE_SENTENCES = {
    "drainage": "Storm-water drain is blocked.", "waterlogging": "Water is accumulating on the street.",
    "streetlight": "Streetlight is not working.", "fallen_pole": "An electric or lamp pole has fallen or is leaning.",
    "road_damage": "Road surface is damaged.", "footpath": "Footpath is broken or unsafe.",
    "tree_fall": "A tree or branch has fallen.", "water_supply": "Water supply problem reported.",
    "water_quality": "Tap water appears contaminated.", "sewerage": "Sewage overflow reported.",
    "open_manhole": "A manhole is open or its cover is broken.", "garbage": "Garbage has accumulated.",
    "illegal_dumping": "Waste or debris has been dumped illegally.", "burning_waste": "Waste is being burnt in the open.",
    "public_health": "Public health concern reported.", "mosquito": "Mosquito breeding reported.",
    "stray_animals": "Stray animals are causing a problem.", "dead_animal": "A dead animal needs removal.",
    "public_toilet": "Public toilet needs cleaning or repair.", "noise": "Noise nuisance reported.",
    "air_pollution": "Dust or smoke pollution reported.", "park": "Park needs maintenance.",
    "encroachment": "Possible encroachment reported.", "illegal_construction": "Possible unauthorised construction.",
    "unsafe_building": "A building may be unsafe.", "street_vendor": "Vending is obstructing the road or footpath.",
    "traffic_signal": "Traffic signal is not working.", "power_outage": "Electricity supply problem reported.",
    "other": "Civic issue reported.",
}
ISSUE_NAMES = {
    "drainage": "Blocked drain", "waterlogging": "Waterlogging", "streetlight": "Streetlight outage", "fallen_pole": "Fallen pole",
    "road_damage": "Road damage", "footpath": "Broken footpath", "tree_fall": "Fallen tree", "water_supply": "Water supply issue",
    "water_quality": "Contaminated water", "sewerage": "Sewer overflow", "open_manhole": "Open manhole", "garbage": "Garbage",
    "illegal_dumping": "Illegal dumping", "burning_waste": "Waste burning", "public_health": "Public health concern",
    "mosquito": "Mosquito breeding", "stray_animals": "Stray animals", "dead_animal": "Dead animal", "public_toilet": "Public toilet",
    "noise": "Noise nuisance", "air_pollution": "Air pollution", "park": "Park maintenance", "encroachment": "Encroachment",
    "illegal_construction": "Unauthorised construction", "unsafe_building": "Unsafe building", "street_vendor": "Street vending",
    "traffic_signal": "Traffic signal", "power_outage": "Power supply", "other": "Civic issue",
}
CRITICAL_WORDS = ["electrocut", "live wire", "sparking", "spark", "collapsed", "fell into", "drowning", "current in water",
                  "करंट", "కరెంట్"]
HIGH_WORDS = ["heavy", "severe", "dangerous", "overflow", "knee deep", "since days", "for days", "accident", "children",
              "dark at night", "very bad", "urgent", "भारी", "खतरनाक", "చాలా"]
STATUS_WORDS = ["status", "update on", "what happened", "progress", "my complaint", "my report", "when will", "any update",
                "स्थिति", "స్థితి"]
QUESTION_WORDS = ["how", "what", "when", "which", "who", "can i", "do i", "is there", "rule", "fee", "timeline",
                  "procedure", "policy", "kitne", "कैसे", "क्या", "ఎలా", "ఏమిటి"]
SERVICE_WORDS = ["apply", "certificate", "new connection", "trade licence", "trade license", "permit", "property tax"]
YES_WORDS = {"yes", "yeah", "yep", "ok", "okay", "sure", "submit", "go ahead", "confirm", "correct", "haan", "han", "ha", "ji",
             "हाँ", "हां", "जी", "ठीक", "అవును", "సరే", "ஆமாம்", "சரி", "ಹೌದು", "ಸರಿ", "হ্যাঁ", "হয়", "હા", "ਹਾਂ",
             "അതെ", "ശരി", "ହଁ", "होय", "हो", "ہاں", "جی", "ها"}
NO_WORDS = {"no", "nope", "cancel", "don't", "do not", "stop", "nahi", "nahin", "नहीं", "ना", "వద్దు", "కాదు", "இல்லை",
            "ಬೇಡ", "ಇಲ್ಲ", "না", "ના", "ਨਹੀਂ", "വേണ്ട", "ନା", "नको", "نہیں"}
MY_WORK_WORDS = ["my task", "my tasks", "my work", "my job", "my jobs", "assigned", "my complaint", "my complaints",
                 "my issues", "my issue", "work order", "work orders", "pending work", "what next", "to do today", "my queue",
                 "मेरे काम", "मेरा काम", "मेरी शिकायतें", "నా పనులు", "నా ఫిర్యాదులు", "என் வேலை"]
HOME_WORDS = ["my street", "my house", "my home", "our street", "our lane", "my lane", "my area", "our area",
              "outside my", "in front of my", "मेरी गली", "मेरे घर", "మా వీధి", "మా ఇంటి"]



def _lang_name(code: str) -> str:
    from app.i18n import name
    return name(code)


def _detect_language(text: str, preferred: str = "en") -> str:
    from app.i18n import detect_script_language
    return detect_script_language(text, preferred)


def _location_phrase(text: str) -> str:
    skip = {"my street", "the street", "my house", "my home", "our street", "my lane", "our lane", "my area", "night",
            "the night", "front of my house", "front of my home"}
    pattern = re.compile(r"\b(?:near|at|opposite|behind|beside|next to|in front of|on|in)\s+((?:the\s+)?[A-Za-z0-9][\w .,'-]{2,60}?)"
                         r"(?=[.,;!?]| and | but | since | for | the drain| drainage| streetlight|$)", re.I)
    for m in pattern.finditer(text):
        phrase = m.group(1).strip(" .,")
        if phrase.lower() in skip or phrase.lower().startswith(("my ", "our ", "the morning", "the evening")):
            continue
        return phrase
    return ""


class DemoProvider(AIProvider):
    name = "demo"
    label = "Demo mode (deterministic rules — no Gemini key configured)"
    live = False

    def analyze(self, text: str, language: str, context: dict) -> MessageAnalysis:
        t = text.lower()
        lang = _detect_language(text, language or "en")
        issues: list[ExtractedIssue] = []
        for cat, words in LEXICON.items():
            if any(w in t for w in words):
                issues.append(ExtractedIssue(category=cat, description=ISSUE_SENTENCES[cat], confidence=0.8))
        found = {i.category for i in issues}
        redundant = {g for specific in found for g in SUPPRESS.get(specific, [])}
        issues = [i for i in issues if i.category not in redundant]
        ref = re.search(r"\b(INC-\d{4}-\d{3,6})\b", text, re.I)
        staff = context.get("role") not in ("citizen", None)
        if staff and any(w in t for w in MY_WORK_WORDS) and not ref:
            intent = "staff_action"  # "my complaints / tasks / assigned issues" = their own work queue, not a new report
        elif ref or (any(w in t for w in STATUS_WORDS) and not issues):
            intent = "status_query"
        elif issues and not (t.strip().startswith(("how", "what", "when", "who", "which")) and "?" in t):
            intent = "report_issue"
        elif any(w in t for w in SERVICE_WORDS):
            intent = "service_request"
        elif re.search(r"\bWO-\d{4}-\d+", text, re.I) or context.get("role") not in ("citizen", None) and any(
                w in t for w in ["assign", "workload", "department status", "pending", "blocked", "notify"]):
            intent = "staff_action"
        elif t.strip() in {"hi", "hello", "namaste", "hey", "नमस्ते", "నమస్తే"}:
            intent = "greeting"
        elif "?" in t or any(t.startswith(w) or f" {w} " in f" {t} " for w in QUESTION_WORDS):
            intent = "knowledge_question"
        else:
            intent = "report_issue" if issues else "other"
        priority, reason, hazards = "medium", "Standard civic fault.", []
        if any(w in t for w in CRITICAL_WORDS):
            priority, reason = "critical", "Possible immediate danger to life reported."
            hazards.append("Electrical or structural danger mentioned")
        elif any(w in t for w in HIGH_WORDS):
            priority, reason = "high", "Report describes a severe or hazardous condition."
        cats = {i.category for i in issues}
        urgent = cats & {"open_manhole", "fallen_pole", "unsafe_building"}
        if urgent and priority != "critical":
            priority, reason = "high", f"{ISSUE_NAMES[sorted(urgent)[0]]} is an immediate safety hazard."
            hazards.append("Risk of injury to passers-by")
        if "streetlight" in cats and cats & {"waterlogging", "drainage"}:
            hazards.append("Standing water on an unlit street at night (fall and electrical risk)")
            if priority == "medium":
                priority, reason = "high", "Waterlogging combined with a dark street creates a safety hazard."
        if "waterlogging" in cats and priority == "medium":
            priority, reason = "high", "Waterlogging affects movement and can spread to homes."
        title = ""
        if issues:
            names = ISSUE_NAMES
            ordered = sorted(cats, key=lambda c: ["waterlogging", "drainage"].index(c) if c in ("waterlogging", "drainage") else 9)
            title = ", ".join(names[c] for c in ordered)[:80]
        loc = _location_phrase(text)
        home = any(w in t for w in HOME_WORDS)
        clar = ""
        if intent == "report_issue" and not loc and not home and not context.get("has_coordinates"):
            clar = "Where exactly is this? Please share a landmark, street name, or pin the location on the map."
        confirmation = "none"
        if context.get("awaiting_question") and not issues:
            words = set(re.findall(r"[\wऀ-෿؀-ۿ']+", t)) | {t.strip(" .!?")}
            if words & NO_WORDS or any(w in t for w in ("don't", "do not")):
                confirmation = "no"
            elif words & YES_WORDS:
                confirmation = "yes"
        return MessageAnalysis(intent=intent, language=lang, issues=issues, location_text=loc, uses_home_location=home,
                               confirmation=confirmation,
                               priority=priority, priority_reason=reason, safety_hazards=hazards, title=title,
                               incident_ref=ref.group(1).upper() if ref else "", clarification_question=clar)

    def run_tools(self, system, history, user_text, tools, execute, context, max_steps=6) -> ToolRunResult:
        """Deterministic planner that imitates tool selection so the full pipeline is exercised offline."""
        names = {t.name for t in tools}
        t = user_text.lower()
        res = ToolRunResult(text="", steps=1)

        def call(name: str, args: dict) -> dict:
            out = execute(name, args)
            res.calls.append((name, args, out))
            return out

        inc_ref = re.search(r"\b(INC-\d{4}-\d{3,6})\b", user_text, re.I)
        wo_ref = re.search(r"\b(WO-\d{4}-\d{3,6})\b", user_text, re.I)
        lines: list[str] = []
        if "list_my_work" in names and not wo_ref and any(w in t for w in MY_WORK_WORDS):
            status = next((s for w, s in [("overdue", "overdue"), ("blocked", "blocked"), ("verif", "awaiting_verification"),
                                          ("new", "new"), ("unassigned", "new"), ("done", "completed"), ("completed", "completed")] if w in t), "open")
            lines.append(_describe_my_work(call("list_my_work", {"status": status, "limit": 8})))
        elif wo_ref and "get_work_order" in names and not any(w in t for w in ["start", "accept", "pause", "resume"]):
            lines.append(_describe_work_order(call("get_work_order", {"work_order_ref": wo_ref.group(1).upper()})))
        elif wo_ref and "update_work_status" in names and any(w in t for w in ["start", "accept", "pause", "resume"]):
            action = next(w for w in ["accept", "start", "pause", "resume"] if w in t)
            out = call("update_work_status", {"work_order_ref": wo_ref.group(1).upper(), "action": action, "note": ""})
            lines.append(out.get("message", "Done."))
        elif (inc_ref or any(w in t for w in STATUS_WORDS + ["incident", "complaint", "report"])) and "get_incident_timeline" in names:
            ref = inc_ref.group(1).upper() if inc_ref else (context.get("recent_incident_refs") or [None])[0]
            if not ref:
                lines.append("I couldn't find a report linked to your account. Please share the reference number (for example INC-2026-00012).")
            else:
                out = call("get_incident_timeline", {"incident_ref": ref})
                lines.append(_describe_timeline(out))
                if any(w in t for w in ["how long", "when will", "timeline", "sla", "deadline"]):
                    k = call("search_municipal_knowledge", {"query": "resolution timeline service level " + " ".join(out.get("categories", [])), "limit": 2})
                    lines.append(_describe_knowledge(k, "resolution timeline"))
        elif any(w in t for w in ["workload", "department status", "how is my department", "pending work"]) and "get_department_status" in names:
            out = call("get_department_status", {"department_code": context.get("department_code") or "SWD"})
            lines.append(_describe_department(out))
        elif any(w in t for w in ["contact", "phone", "who handles", "helpline", "number for"]) and "get_department_contacts" in names:
            cat = next((c for c, ws in LEXICON.items() if any(w in t for w in ws)), "")
            out = call("get_department_contacts", {"category": cat} if cat else {})
            lines.append(_describe_contacts(out))
        else:
            out = call("search_municipal_knowledge", {"query": user_text, "limit": 3})
            lines.append(_describe_knowledge(out, user_text))
        res.text = "\n\n".join(l for l in lines if l)
        return res

    def summarize(self, instruction: str, facts: dict, language: str = "en") -> str:
        f = facts
        parts = [f"{f.get('open_incidents', 0)} open incidents ({f.get('critical_open', 0)} critical, {f.get('high_open', 0)} high priority) "
                 f"and {f.get('open_work_orders', 0)} open work orders across {f.get('departments_active', 0)} departments."]
        if f.get("blocked_work_orders"):
            parts.append(f"{len(f['blocked_work_orders'])} work order(s) are blocked: "
                         + "; ".join(f"{b['ref']} ({b['department']}): {b['blocker'].rstrip('.')}" for b in f["blocked_work_orders"][:3]) + ".")
        if f.get("overdue_work_orders"):
            parts.append(f"{f['overdue_work_orders']} work order(s) are past their due time.")
        if f.get("pending_verifications"):
            parts.append(f"{f['pending_verifications']} completion(s) are waiting for supervisor verification.")
        if f.get("busiest_department"):
            b = f["busiest_department"]
            parts.append(f"Highest open workload: {b['name']} with {b['open']} work orders.")
        if f.get("critical_incidents"):
            parts.append("Needs attention first: " + "; ".join(f"{c['ref']} {c['title']} ({c['ward']})" for c in f["critical_incidents"][:3]) + ".")
        if f.get("simulated_alerts"):
            parts.append(f"{f['simulated_alerts']} SIMULATED sensor alert(s) in the last 24 hours.")
        if f.get("dependencies"):
            parts.append(f"{f['dependencies']} cross-department dependency link(s) are active.")
        return " ".join(parts)


def _describe_timeline(out: dict) -> str:
    if out.get("error"):
        return out["error"]
    lines = [f"**{out['ref']} — {out['title']}** is currently **{out['status'].replace('_', ' ')}** (priority {out['priority']})."]
    for wo in out.get("work_orders", []):
        lines.append(f"• {wo['department']}: {wo['title']} — {wo['status'].replace('_', ' ')}"
                     + (f", {wo['progress_pct']}% done" if wo.get("progress_pct") else ""))
    recent = out.get("timeline", [])[-3:]
    if recent:
        lines.append("Latest updates:")
        lines += [f"• {e['at'][:16].replace('T', ' ')} — {e['message']}" for e in recent]
    return "\n".join(lines)


def _best_sentences(text: str, query: str, n: int = 3) -> str:
    from app.services.knowledge import tokenize

    lines = [l.strip(" -•") for l in text.splitlines() if l.strip()]
    sentences = [s.strip() for l in lines for s in re.split(r"(?<=[.!?])\s+", l) if len(s.strip()) > 3]
    q = set(tokenize(query))
    if not q:
        return " ".join(sentences[:n])
    scored = sorted(range(len(sentences)), key=lambda i: (-len(q & set(tokenize(sentences[i]))), i))[:n]
    return " ".join(sentences[i] for i in sorted(scored))


def _describe_knowledge(out: dict, query: str = "") -> str:
    results = out.get("results", [])
    if not results:
        return ("I couldn't find an official document that answers this. I don't want to guess about municipal rules — "
                "please contact the ward office, or ask me about reporting an issue or checking a complaint.")
    top = results[0]
    if query:
        from app.services.knowledge import tokenize

        q = set(tokenize(query)) - {"long", "take", "tell", "know", "please", "happen", "time"}
        covered = q & set(tokenize(top["title"] + " " + top["heading"] + " " + top["text"]))
        if q and len(covered) / len(q) < 0.4:
            return ("I couldn't find an official document that answers this, and I won't guess about municipal rules. "
                    "Please check with the ward office or the Citizen Services Cell. I can help you report a problem "
                    "or check a complaint.")
    excerpt = _best_sentences(top["text"], query)
    label = "Official document" if top["is_official"] else "Guidance note"
    text = f"According to **{top['title']}**" + (f" ({top['heading']})" if top["heading"] else "") + f" — {label}:\n\n{excerpt}"
    if len(results) > 1:
        text += "\n\nRelated: " + "; ".join(r["title"] + (f" › {r['heading']}" if r["heading"] else "") for r in results[1:3])
    return text


def _describe_my_work(out: dict) -> str:
    if out.get("error"):
        return out["error"]
    rows = out.get("work_orders", [])
    if not rows:
        return f"There is nothing {out['filter'].replace('_', ' ')} {out['scope']} right now."
    lines = [f"**{out['total']} work order(s) {out['scope']}** ({out['filter'].replace('_', ' ')}), most urgent first:"]
    for w in rows:
        extra = []
        if w.get("overdue"):
            extra.append("OVERDUE")
        if w.get("waits_for"):
            extra.append(f"waits for {w['waits_for']}")
        if w.get("blocker"):
            extra.append(f"blocked: {w['blocker']}")
        lines.append(f"• **{w['ref']}** — {w['title']} at {w['location'] or 'location on map'} · {w['priority']} priority · "
                     f"{w['status']}" + (f" · {w['progress_pct']}% done" if w.get("progress_pct") else "") + (f" · {'; '.join(extra)}" if extra else ""))
    return "\n".join(lines)


def _describe_work_order(out: dict) -> str:
    if out.get("error"):
        return out["error"]
    text = (f"**{out['ref']} — {out['title']}** ({out['status']}, {out['priority']} priority) at {out['location']}.\n"
            f"Instructions: {out['instructions'] or '—'}\nNext step: {out['next_actions']}.")
    if out.get("waits_for"):
        text += f"\nWaits for {out['waits_for']}: {out.get('dependency_note') or ''}"
    if out.get("pending_requests"):
        text += f"\nWaiting on: {', '.join(out['pending_requests'])}."
    return text


def _describe_department(out: dict) -> str:
    if out.get("error"):
        return out["error"]
    return (f"**{out['department']}** has {out['open_work_orders']} open work orders "
            f"({out['by_status']}). {out['blocked']} blocked, {out['pending_verification']} waiting for verification, "
            f"{out['overdue']} overdue. Field staff: {out['field_staff']}.")


def _describe_contacts(out: dict) -> str:
    rows = out.get("departments", [])
    if not rows:
        return "I couldn't find that department."
    return "\n".join(f"• **{d['name']}** — {d['phone']} · {d['email']}" + (" (external authority, simulated)" if d.get("is_external") else "")
                     for d in rows[:4])


# ====================================================================================== factory
_provider: AIProvider | None = None


def get_provider() -> AIProvider:
    global _provider
    if _provider is None:
        s = get_settings()
        use_gemini = s.ai_provider in ("gemini", "auto")
        if use_gemini and s.gemini_enabled:
            try:
                _provider = GeminiProvider(s.gemini_model,
                                           [m.strip() for m in s.gemini_fallback_models.split(",") if m.strip()],
                                           s.gemini_timeout_seconds)
            except Exception as e:  # noqa: BLE001
                log.warning("Gemini unavailable (%s); falling back to demo provider", e)
                _provider = DemoProvider()
        else:
            _provider = DemoProvider()
    return _provider


def fallback_provider() -> AIProvider:
    return DemoProvider()


def reset_provider() -> None:
    global _provider
    _provider = None
