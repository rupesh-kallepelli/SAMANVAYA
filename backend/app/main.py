import logging

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.provider import get_provider
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.deps import user_from_token
from app.routes import admin, approvals, assistant, auth, incidents, knowledge, operations, work_orders
from app.services.realtime import hub

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("samanvaya")
settings = get_settings()

app = FastAPI(title="SAMANVAYA API", version="1.0.0",
              description="One City. One Connected Intelligence. Municipal coordination platform API.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors()[:5]:
        field = ".".join(str(x) for x in e["loc"] if x not in ("body", "query", "path"))
        msgs.append(f"{field}: {e['msg']}" if field else e["msg"])
    return JSONResponse(status_code=422, content={"detail": "; ".join(msgs)})


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("Unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on our side. Please try again."})


for r in (auth.router, incidents.router, work_orders.router, approvals.router, operations.router, assistant.router,
          knowledge.router, admin.router, admin.public):
    app.include_router(r)


@app.get("/api/health")
def health():
    p = get_provider()
    return {"status": "ok", "ai_provider": p.name, "live_ai": p.live, "database": "sqlite" if settings.is_sqlite else "postgresql",
            "demo_mode": settings.demo_mode}


@app.get("/api/languages")
def languages():
    from app.i18n import LANGUAGES, assistant_strings
    human = {"en", "hi", "te"}
    have = assistant_strings()
    return [{"code": c, "name": v[0], "label": v[1], "speech": v[2], "script": v[3], "rtl": v[4],
             "assistant_replies": c in have, "machine_translated": c not in human} for c, v in LANGUAGES.items()]


@app.websocket("/api/voice/live")
async def live_voice(ws: WebSocket, token: str = "", conversation_id: int | None = None, language: str | None = None):
    """Real-time two-way voice with Gemini Live. The browser streams 16 kHz PCM; we stream 24 kHz speech back."""
    from app.ai.live_voice import LiveVoiceSession
    from app.i18n import CODES

    db = SessionLocal()
    try:
        user = user_from_token(db, token)
        allowed = bool(user and user.can("assistant.use"))
        user_id = user.id if user else None
    finally:
        db.close()
    if not allowed:
        await ws.close(code=4401)
        return
    if not settings.gemini_enabled:
        await ws.accept()
        await ws.send_text('{"type": "error", "message": "Live voice needs a Gemini API key on the server."}')
        await ws.close()
        return
    await ws.accept()
    try:
        await LiveVoiceSession(ws, user_id, conversation_id, language if language in CODES else None).run()
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        log.exception("live voice session failed: %s", e)
    finally:
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


@app.websocket("/api/ws")
async def websocket(ws: WebSocket, token: str = ""):
    db = SessionLocal()
    try:
        user = user_from_token(db, token)
    finally:
        db.close()
    if not user:
        await ws.close(code=4401)
        return
    await hub.connect(user.id, ws)
    try:
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text('{"event":"pong"}')
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(user.id, ws)


# Single-service deployment (Cloud Run): serve the built React app from the same origin as the API.
# Registered last so every /api route above takes precedence.
if settings.web_dir and (settings.web_dir / "index.html").is_file():
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    _web = settings.web_dir.resolve()
    app.mount("/assets", StaticFiles(directory=_web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        f = (_web / path).resolve()
        if path and f.is_file() and f.is_relative_to(_web):
            return FileResponse(f)
        return FileResponse(_web / "index.html", headers={"Cache-Control": "no-cache"})
