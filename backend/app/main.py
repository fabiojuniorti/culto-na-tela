import json
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import PROJECTION_SETTING_KEY, router
from app.api.spotify import router as spotify_router
from app.core.config import get_settings
from app.db.models import Setting
from app.db.seed import DEMO_TITLE, remove_demo_song
from app.db.session import SessionLocal, init_db
from app.services import updater as updater_service
from app.services.projection.state import hub

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.media_path.mkdir(parents=True, exist_ok=True)
    init_db()
    updater_service.mark_healthy()
    with SessionLocal() as db:
        remove_demo_song(db)
        saved = db.get(Setting, PROJECTION_SETTING_KEY)
        if saved:
            try:
                state = json.loads(saved.value_json)
            except json.JSONDecodeError:
                state = None
            if isinstance(state, dict) and state.get("title") != DEMO_TITLE:
                hub.restore(state)
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "API local para operador de multimídia: músicas, letras sincronizadas, "
        "fila do culto, Bíblia, fundos e projeção."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(spotify_router)


@app.get("/")
def root() -> dict[str, str]:
    return {"app": settings.app_name, "docs": "/docs", "health": "/api/health"}
