"""Assemble the final SAMANVAYA demo video.

Inputs (this folder): raw video (video_path.txt), marks.json, n01..n10.wav + narration.json, call.webm + call.json.
Outputs: SAMANVAYA-demo.mp4, SAMANVAYA-demo.en.srt (narration + call translation), call_en.srt (burned in).
Usage: python post.py --cut 151.6 202.8
"""
import argparse
import json
import subprocess
from pathlib import Path

from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials

D = Path(__file__).parent
ap = argparse.ArgumentParser()
ap.add_argument("--cut", nargs=2, type=float, action="append", default=[], help="remove [a, b] seconds of the raw video")
args = ap.parse_args()

raw = Path((D / "video_path.txt").read_text().strip())
M = json.loads((D / "marks.json").read_text())
marks, raw_end = M["marks"], M["end"]
N = json.loads((D / "narration.json").read_text())
call = json.loads((D / "call.json").read_text(encoding="utf-8"))
start = next(m["t"] for m in marks if m["name"] == "n01")

# Keep-segments in raw time, and a raw -> output time map.
cuts = sorted(tuple(c) for c in args.cut)
keep, cur = [], start
for a, b in cuts:
    keep.append((cur, a)); cur = b
keep.append((cur, raw_end))


def out_t(t: float) -> float:
    acc = 0.0
    for a, b in keep:
        if t < a:
            return acc
        if t <= b:
            return acc + (t - a)
        acc += b - a
    return acc


total = sum(b - a for a, b in keep)

# ---- narration texts (from gen_audio.py) for the sidecar captions
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("gen_audio", D / "gen_audio.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
NARRATION = _mod.NARRATION

# ---- call caption cues: group the live transcript by speaker turn, translate to English
said, heard = call["said"], call["heard"]
# Rebuild turns from the event order: 'you' / 'assistant' events are in call["events"] with times; texts in lists.
ti = {"you": iter(heard), "assistant": iter(said)}
turns = []
for e in call["events"]:
    if e["type"] in ("you", "assistant"):
        txt = next(ti[e["type"]], "")
        if turns and turns[-1]["who"] == e["type"] and e["t"] - turns[-1]["end"] < 2.5:
            turns[-1]["text"] += txt; turns[-1]["end"] = e["t"]
        else:
            turns.append({"who": e["type"], "text": txt, "start": e["t"], "end": e["t"]})
    elif e["type"] == "turn_complete" and turns and turns[-1]["who"] == "assistant":
        turns[-1]["end"] = max(turns[-1]["end"], e["t"])

tok = subprocess.run("gcloud auth print-access-token", shell=True, capture_output=True, text=True).stdout.strip()
g = genai.Client(vertexai=True, project="samanvaya-navapur-6659", location="global", credentials=Credentials(tok))
prompt = ("Translate each Hindi line to short, natural English for video subtitles. Spelled-out reference numbers like "
          "'I N C 2026 00031' become 'INC-2026-00031'. Return a JSON list of strings, same order.\n" +
          json.dumps([t["text"] for t in turns], ensure_ascii=False))
r = g.models.generate_content(model="gemini-3.8-flash", contents=prompt,
                              config=types.GenerateContentConfig(response_mime_type="application/json"))
english = json.loads(r.text)
for t, en in zip(turns, english):
    t["en"] = en
    print(f"{t['who']:9s} {t['start']:.1f}-{t['end']:.1f}  {en}")


def ts(s: float) -> str:
    s = max(0.0, s); h = int(s // 3600); m = int(s % 3600 // 60); sec = s % 60
    return f"{h:02d}:{m:02d}:{sec:06.3f}".replace(".", ",")


def wrap(text: str, width: int = 62) -> str:
    words, lines, line = text.split(), [], ""
    for w in words:
        if len(line) + len(w) + 1 > width and line:
            lines.append(line); line = w
        else:
            line = (line + " " + w).strip()
    lines.append(line)
    return "\n".join(lines)


# The caller's transcript arrives after she stops; her real speaking times come from the mic.wav schedule.
mic = json.loads((D / "mic.json").read_text())
you_turns = [t for t in turns if t["who"] == "you"]
sched = [(call["offset_s"] + 4.0, mic["report_s"]), (call["offset_s"] + mic["yes_at_s"], 2.6)]
for t, (s0, dur) in zip(you_turns, sched):
    t["start"], t["end"] = s0, s0 + dur

call_cues = []
for t in turns:
    a = out_t(t["start"]) - 0.3
    b = out_t(t["end"]) + (1.8 if t["who"] == "assistant" else 1.0)
    label = "Caller (Hindi): " if t["who"] == "you" else "Gemini Live (Hindi): "
    call_cues.append((a, b, wrap(label + t["en"])))
# a header cue for the whole call
c0, c1 = out_t(call["callStart"]), out_t(max(t["end"] for t in turns) + 2.5)
with open(D / "call_en.srt", "w", encoding="utf-8") as f:
    k = 1
    f.write(f"{k}\n{ts(c0)} --> {ts(c1)}\n{{\\an8}}Real call on the live site · English translation added\n\n"); k += 1
    for a, b, txt in call_cues:
        f.write(f"{k}\n{ts(a)} --> {ts(b)}\n{txt}\n\n"); k += 1

# ---- full sidecar captions: narration + call translation
side = []
for m in marks:
    if m["name"] in NARRATION:
        a = out_t(m["t"]); text = NARRATION[m["name"]].replace("Samanvaya", "SAMANVAYA")
        # split narration into sentence chunks spread over its duration
        parts = [p.strip() + "." for p in text.replace("?", ".").split(".") if p.strip()]
        dur = N[m["name"]]; total_chars = sum(len(p) for p in parts); t = a
        for p in parts:
            d = dur * len(p) / total_chars
            side.append((t, t + d, wrap(p, 70))); t += d
side += call_cues
side.sort()
with open(D / "SAMANVAYA-demo.en.srt", "w", encoding="utf-8") as f:
    for k, (a, b, txt) in enumerate(side, 1):
        f.write(f"{k}\n{ts(a)} --> {ts(b)}\n{txt}\n\n")

# ---- ffmpeg graph
inputs = ["-i", str(raw)]
fc = []
vparts = []
for i, (a, b) in enumerate(keep):
    fc.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,fps=30[v{i}]")
    vparts.append(f"[v{i}]")
fc.append(f"{''.join(vparts)}concat=n={len(keep)}:v=1:a=0[vc]")
fc.append(f"[vc]fade=t=in:st=0:d=0.6,fade=t=out:st={total - 1.2:.3f}:d=1.2,"
          f"subtitles=call_en.srt:force_style='FontName=Segoe UI,FontSize=12,PrimaryColour=&H00FFFFFF,"
          f"BackColour=&H96000000,BorderStyle=3,Outline=6,Shadow=0,MarginV=22'[vout]")
amix = []
idx = 1
for m in marks:
    if m["name"] in NARRATION:
        inputs += ["-i", str(D / f"{m['name']}.wav")]
        delay = int(out_t(m["t"]) * 1000) + 150
        fc.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-1.5:LRA=11,"
                  f"adelay={delay}|{delay}[a{idx}]")
        amix.append(f"[a{idx}]"); idx += 1
inputs += ["-i", str(D / "call.webm")]
cdelay = int(out_t(call["offset_s"]) * 1000)
call_end = out_t(max(t["end"] for t in turns) + 3.0) - out_t(call["offset_s"])
fc.append(f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=end={call_end:.2f},"
          f"loudnorm=I=-17:TP=-1.5:LRA=11,afade=t=out:st={call_end - 0.8:.2f}:d=0.8,adelay={cdelay}|{cdelay}[ac]")
amix.append("[ac]")
fc.append(f"{''.join(amix)}amix=inputs={len(amix)}:normalize=0:dropout_transition=0,"
          f"atrim=end={total:.3f},afade=t=out:st={total - 1.2:.3f}:d=1.2[aout]")
(D / "graph.txt").write_text(";\n".join(fc), encoding="utf-8")
cmd = ["ffmpeg", "-y", "-v", "error", "-stats", *inputs, "-/filter_complex", "graph.txt", "-map", "[vout]", "-map", "[aout]",
       "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
       "-movflags", "+faststart", "-t", f"{total:.3f}", "SAMANVAYA-demo.mp4"]
subprocess.run(cmd, cwd=D, check=True)
print(f"done: {total:.1f}s")
