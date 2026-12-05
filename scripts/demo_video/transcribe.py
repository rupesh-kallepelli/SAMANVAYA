"""Transcribe WAV files with Gemini (Vertex, gcloud token) to check what the TTS actually said."""
import subprocess
import sys

from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials

tok = subprocess.run("gcloud auth print-access-token", shell=True, capture_output=True, text=True).stdout.strip()
c = genai.Client(vertexai=True, project="samanvaya-navapur-6659", location="global", credentials=Credentials(tok))
for p in sys.argv[1:]:
    data = open(p, "rb").read()
    r = c.models.generate_content(model="gemini-3.8-flash", contents=[
        types.Part.from_bytes(data=data, mime_type="audio/wav"),
        "Transcribe this audio verbatim. Output only the words spoken."])
    print(p.split("\\")[-1], "=>", (r.text or "").strip())
