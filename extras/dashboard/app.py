"""
extras/dashboard/app.py — FastAPI application factory for the Loadout dashboard.

All FastAPI imports are deferred inside create_app() so the module can be
imported without FastAPI installed (CONTRACT.md §8).

v1.5 trust-boundary note:
    POST /api/reminders is a NEW WRITE PATH.  Dashboard-submitted messages are
    sanitised by ``_sanitize_dashboard_message()`` before enqueueing, and every
    enqueued entry carries a ``source: "dashboard"`` field so downstream hooks
    can render a visible trust boundary (prefix ``[USER-DASHBOARD]``) in Claude's
    additionalContext.  See extras/proactive/reminders.py for the injection-risk
    documentation.
"""

from __future__ import annotations

import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Prompt-injection sanitisation (Blocker 2 / W4 warning fix)
# Source of truth moved to installer/_sanitize.py — import from there.
# ---------------------------------------------------------------------------

from installer._sanitize import sanitize_or_raise as _sanitize_or_raise


def _sanitize_dashboard_message(message: str) -> str | None:
    """Return the message if safe, or None if a prompt-injection pattern is detected.

    Logs to stderr when rejecting so operators can audit attempts.
    """
    try:
        return _sanitize_or_raise(message, max_len=len(message) + 1)  # length checked by caller
    except ValueError as exc:
        print(
            f"[loadout-dashboard] Rejected message for injection pattern: {message!r} ({exc})",
            file=sys.stderr,
        )
        return None


# Centcom log paths (CONTRACT.md §8 + CLAUDE.md)
_CLASSIFICATIONS_LOG = (
    Path.home() / ".claude" / "skills" / "auto-invoke" / "log" / "classifications.jsonl"
)
_INVOCATIONS_LOG = (
    Path.home() / ".claude" / "skills" / "auto-invoke" / "log" / "invocations.jsonl"
)


def create_app():  # -> FastAPI
    """
    Build and return the FastAPI application.

    FastAPI, Jinja2, and related imports happen here so that
    ``from extras.dashboard import create_app`` works even when FastAPI is
    absent (import cost only paid at server start).
    """
    from fastapi import FastAPI, Query, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import HTMLResponse, JSONResponse
    from fastapi.staticfiles import StaticFiles
    from fastapi.templating import Jinja2Templates

    from . import csrf
    from .readers import (
        list_superbrain,
        read_manifest,
        read_voice_last_response,
        tail_jsonl,
        voice_status,
    )

    _here = Path(__file__).parent
    _templates = Jinja2Templates(directory=str(_here / "templates"))
    # Jinja2Templates enables autoescaping for .html by default.

    app = FastAPI(title="Loadout Dashboard", version="1.0.0")

    # CORS lock: allow only the dashboard's own origin (W1 / Warning fix).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:8770", "http://127.0.0.1:8770"],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["X-Loadout-CSRF", "Content-Type"],
    )

    app.mount("/static", StaticFiles(directory=str(_here / "static")), name="static")

    # ------------------------------------------------------------------
    # HTML
    # ------------------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        """Render the single-page dashboard."""
        return _templates.TemplateResponse("index.html", {"request": request})

    # ------------------------------------------------------------------
    # API — Manifest
    # ------------------------------------------------------------------

    @app.get("/api/manifest")
    async def api_manifest():
        """Return the installed manifest or {"installed": false}."""
        data = read_manifest()
        if data is None:
            return JSONResponse({"installed": False})
        return JSONResponse(data)

    # ------------------------------------------------------------------
    # API — Centcom logs
    # ------------------------------------------------------------------

    @app.get("/api/classifications")
    async def api_classifications(limit: int = Query(50, ge=1, le=500)):
        """Return the last *limit* centcom classification log entries."""
        # Resolve the log path at request time so tests can monkeypatch Path.home()
        log = (
            Path.home()
            / ".claude"
            / "skills"
            / "auto-invoke"
            / "log"
            / "classifications.jsonl"
        )
        entries = tail_jsonl(log, limit)
        # Return newest first
        return JSONResponse(list(reversed(entries)))

    @app.get("/api/invocations")
    async def api_invocations(limit: int = Query(50, ge=1, le=500)):
        """Return the last *limit* centcom invocation log entries."""
        log = (
            Path.home()
            / ".claude"
            / "skills"
            / "auto-invoke"
            / "log"
            / "invocations.jsonl"
        )
        entries = tail_jsonl(log, limit)
        return JSONResponse(list(reversed(entries)))

    # ------------------------------------------------------------------
    # API — Superbrain nodes
    # ------------------------------------------------------------------

    @app.get("/api/superbrain/nodes")
    async def api_superbrain_nodes(
        domain: str | None = Query(None),
        type: str | None = Query(None, alias="type"),
        limit: int = Query(50, ge=1, le=500),
    ):
        """
        List superbrain node summaries (frontmatter only).

        Returns [] for unsafe domain/type values (path-traversal guard).
        """
        nodes = list_superbrain(domain=domain, type_=type, limit=limit)
        return JSONResponse(nodes)

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    @app.get("/healthz")
    async def healthz():
        """Liveness check."""
        return JSONResponse({"ok": True})

    # ------------------------------------------------------------------
    # v1.5: CSRF token
    # ------------------------------------------------------------------

    @app.get("/api/csrf")
    async def api_csrf():
        """Issue a per-session CSRF token with a 1-hour TTL."""
        return JSONResponse({"token": csrf.issue()})

    # ------------------------------------------------------------------
    # v1.5: OS-scheduled tasks
    # ------------------------------------------------------------------

    @app.get("/api/scheduled")
    async def api_scheduled():
        """Return the list of OS-scheduled tasks from the scheduling module.

        Returns [] gracefully if the scheduling module is not yet installed.
        """
        try:
            from extras.scheduling.scheduler import list_scheduled  # parallel agent
            return JSONResponse(list_scheduled())
        except ImportError:
            return JSONResponse([])
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": str(exc)})

    # ------------------------------------------------------------------
    # v1.5: Voice endpoints
    # ------------------------------------------------------------------

    @app.get("/api/voice/last_response")
    async def api_voice_last_response():
        """Return the last voice transcript (up to 64 KB), or empty string."""
        content = read_voice_last_response()
        return JSONResponse({"content": content})

    @app.get("/api/voice/status")
    async def api_voice_status():
        """Return {listening, model_present, last_wake}."""
        return JSONResponse(voice_status())

    # ------------------------------------------------------------------
    # v1.5: POST /api/reminders — CSRF-protected
    # ------------------------------------------------------------------
    # NOTE: `from __future__ import annotations` (PEP 563) turns all annotations
    # into strings.  FastAPI 0.136 cannot resolve the string "Request" back to
    # the class when it's defined inside a factory function, so it misclassifies
    # the parameter as a query param.  Work-around: define the handler without an
    # annotation and then set __annotations__ to the real class object before
    # registering the route.

    async def _api_post_reminder(request):
        """Enqueue a dashboard reminder. Requires X-Loadout-CSRF header."""
        token = request.headers.get("X-Loadout-CSRF", "")
        if not csrf.verify(token):
            return JSONResponse({"error": "invalid CSRF"}, status_code=403)

        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse({"error": "invalid JSON body"}, status_code=400)

        message = body.get("message", "")
        if isinstance(message, str):
            message = message.strip()
        else:
            message = ""

        if not message or len(message) > 1000:
            return JSONResponse(
                {"error": "message required, max 1000 chars"}, status_code=400
            )

        # Sanitise for prompt-injection before enqueueing (Blocker 2).
        clean = _sanitize_dashboard_message(message)
        if clean is None:
            return JSONResponse(
                {"error": "potentially injection-bearing content; rejected"},
                status_code=400,
            )

        from datetime import datetime, timezone
        from extras.proactive.reminders import enqueue

        entry = enqueue("dashboard", clean, datetime.now(timezone.utc))
        # Mark as dashboard-origin so session_start_hook can prefix [USER-DASHBOARD].
        entry["source"] = "dashboard"
        return JSONResponse({"ok": True, "id": entry["id"]})

    # Set the annotation to the real Request class so FastAPI sees it correctly.
    _api_post_reminder.__annotations__ = {"request": Request}
    app.post("/api/reminders")(_api_post_reminder)

    return app
