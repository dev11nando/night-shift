"""Painel local: a API (``/api``) e o front compilado (``/app``). Ver docs/EVOLUCAO.md."""

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session, sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware

from night_shift import __version__
from night_shift.adapters.gmail.auth import GmailAuth
from night_shift.adapters.questions import Question
from night_shift.adapters.storage.models import Job
from night_shift.domain.candidate import Candidate
from night_shift.web.api import build_api
from night_shift.web.cv_api import build_cv_api
from night_shift.web.extension_api import build_extension_api
from night_shift.web.frontend import DIST, NOT_BUILT
from night_shift.web.gmail_api import build_gmail_api
from night_shift.web.interview_api import Interviewer, build_interview_api
from night_shift.web.messages_api import build_messages_api
from night_shift.web.profile_api import build_profile_api
from night_shift.web.system_api import build_system_api
from night_shift.web.tracking_api import build_tracking_api

# Endereços do painel antigo, que podem estar nos seus favoritos.
MOVED = {
    "/fila": "/app/",
    "/ao-vivo": "/app/#/motor",
    "/funil": "/app/#/candidaturas",
    "/outreach": "/app/#/mensagens",
    "/respostas": "/app/#/perfil",
    "/mercado": "/app/#/mercado",
}


def create_app(
    sessions: sessionmaker[Session],
    auto_threshold: int = 85,
    cv_dir: Path | None = None,
    shots_dir: Path | None = None,
    schedule_status: Callable[[], str] | None = None,
    on_turn_off: Callable[[], list[str]] | None = None,
    logs_dir: Path | None = None,
    request_stop: Callable[[], None] | None = None,
    start_run: Callable[[], str] | None = None,
    make_candidate: Callable[[dict[str, str], Job | None], Candidate] | None = None,
    form_questions: Callable[[str, str], list[Question]] | None = None,
    profile_file: Path | None = None,
    cv_source: Callable[[str, str], Path] | None = None,
    interviewer: Interviewer | None = None,
    gmail: GmailAuth | None = None,
    sender_name: Callable[[], str] = str,
    frontend_dir: Path = DIST,
) -> FastAPI:
    """``auto_threshold``: nota mínima para uma vaga de fonte de baixo risco ir para a fila
    automática (``automation.auto_apply_min_score`` no profile.yaml)."""
    app = FastAPI(title="night-shift", docs_url=None, redoc_url=None)
    # Só atende pelo nome local: um site que aponte o próprio domínio para 127.0.0.1 (DNS
    # rebinding) não consegue ler suas respostas. "testserver" é o cliente de teste.
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    app.include_router(
        build_api(
            sessions,
            auto_threshold,
            cv_dir=cv_dir,
            shots_dir=shots_dir,
            logs_dir=logs_dir,
            start_run=start_run,
            request_stop=request_stop,
            make_candidate=make_candidate,
            form_questions=form_questions,
        )
    )
    app.include_router(build_tracking_api(sessions))
    app.include_router(build_messages_api(sessions, cv_dir))
    if gmail is not None:
        app.include_router(build_gmail_api(sessions, gmail, cv_dir, sender_name))
    app.include_router(build_interview_api(sessions, interviewer))
    app.include_router(
        build_profile_api(
            sessions,
            profile_file=profile_file,
            cv_dir=cv_dir,
            logs_dir=logs_dir,
            make_candidate=make_candidate,
            cv_source=cv_source,
        )
    )
    app.include_router(
        build_system_api(sessions, schedule_status=schedule_status, on_turn_off=on_turn_off)
    )
    if profile_file and cv_dir and cv_source:
        app.include_router(build_cv_api(profile_file, cv_dir, cv_source))
    if make_candidate is not None:
        app.include_router(build_extension_api(sessions, auto_threshold, make_candidate, cv_dir))

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "version": __version__}

    @app.get("/", include_in_schema=False)
    def root(request: Request):
        # Só o login do Google volta para a raiz com ``state`` (ver web/gmail_api.py).
        if "state" in request.query_params:
            return RedirectResponse(f"/api/gmail/callback?{request.url.query}")
        return RedirectResponse("/app/")

    def moved(to: str) -> Callable[[], RedirectResponse]:
        return lambda: RedirectResponse(to)

    for old, new in MOVED.items():
        app.add_api_route(old, moved(new), include_in_schema=False, response_model=None)

    if (frontend_dir / "index.html").exists():
        app.mount("/app", StaticFiles(directory=frontend_dir, html=True), name="app")
    else:

        @app.get("/app/", response_class=HTMLResponse)
        def app_not_built():
            return HTMLResponse(NOT_BUILT, status_code=503)

    return app
