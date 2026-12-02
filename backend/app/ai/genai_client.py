"""One place that builds the Google Gen AI client: Gemini API key (local dev) or Vertex AI (Google Cloud)."""
from app.core.config import get_settings


def make_client(*, live: bool = False, location: str | None = None, timeout_ms: int | None = None,
                retries: int | None = None):
    from google import genai
    from google.genai import types

    s = get_settings()
    opts: dict = {}
    if timeout_ms:
        opts["timeout"] = timeout_ms
    if retries is not None:
        opts["retry_options"] = types.HttpRetryOptions(attempts=retries)
    if s.gemini_vertex:
        # Application Default Credentials: the Cloud Run service account, or `gcloud auth application-default login`.
        return genai.Client(vertexai=True, project=s.google_cloud_project,
                            location=location or (s.gemini_live_location if live else s.google_cloud_location),
                            http_options=types.HttpOptions(**opts) if opts else None)
    if live:
        opts["api_version"] = "v1beta"  # the Live API is only on v1beta with an API key
    return genai.Client(api_key=s.gemini_api_key.strip(), http_options=types.HttpOptions(**opts) if opts else None)
