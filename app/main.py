from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import services
from app.db import SessionLocal, get_db, init_db
from app.routers.daily import router as daily_router
from app.routers.game import router as game_router
from app.routers.internal import router as internal_router
from app.routers.scores import router as scores_router
from app.routers.telemetry import router as telemetry_router
from app.seed import backfill_continents, seed_countries_if_empty

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_countries_if_empty(db)
        backfill_continents(db)
    finally:
        db.close()
    yield


app = FastAPI(title="pop-higher-or-lower", lifespan=lifespan)
app.include_router(scores_router)
app.include_router(game_router)
app.include_router(daily_router)
app.include_router(telemetry_router)
app.include_router(internal_router)
app.mount("/flags", StaticFiles(directory=PROJECT_ROOT / "flags"), name="flags")
CONTINENTS_DIR = PROJECT_ROOT / "frontend" / "public" / "continents"
if CONTINENTS_DIR.is_dir():
    app.mount(
        "/continents",
        StaticFiles(directory=CONTINENTS_DIR),
        name="continents",
    )
DESIGN_MOCKS_DIR = PROJECT_ROOT / "design-mocks"
if DESIGN_MOCKS_DIR.is_dir():
    app.mount(
        "/design-assets",
        StaticFiles(directory=DESIGN_MOCKS_DIR),
        name="design-assets",
    )
# Production frontend build (frontend/dist) is served by the backend;
# in development Vite serves it instead and proxies /api + /flags +
# /continents here.
if (FRONTEND_DIST / "assets").is_dir():
    app.mount(
        "/assets",
        StaticFiles(directory=FRONTEND_DIST / "assets"),
        name="assets",
    )

templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/design-mocks")
def design_mocks_gallery(request: Request):
    """Style-mock gallery: embedded screenshots of each candidate theme."""
    if not DESIGN_MOCKS_DIR.is_dir():
        raise HTTPException(status_code=404)
    themes = [
        {
            "name": "A — Editorial Light",
            "file": "theme-a-editorial.html",
            "stem": "theme-a-editorial",
            "meta": "Fraunces + Inter · paper / vermilion / sage",
            "desc": "Warm paper, serif wordmark with an italic accent, flags matted like newspaper illustrations, hairline rules and square-ish corners.",
        },
        {
            "name": "B — Swiss Poster",
            "file": "theme-b-swiss.html",
            "stem": "theme-b-swiss",
            "meta": "Archivo · white / black / Swiss red",
            "desc": "Maximum-contrast poster style: black uppercase grotesque, red periods, zero-radius tiles with hard offset shadows, winner tile inverted to black.",
        },
        {
            "name": "C — Midnight Slate",
            "file": "theme-c-slate.html",
            "stem": "theme-c-slate",
            "meta": "Space Grotesk + Inter + Plex Mono · slate / amber",
            "desc": "The current dark direction, made deliberate: slate panels, amber as the single brand accent, mono numerals, win/lose washes kept functional.",
        },
        {
            "name": "D — Field Atlas",
            "file": "theme-d-field.html",
            "stem": "theme-d-field",
            "meta": "Instrument Serif + Sans · sage / moss / clay",
            "desc": "Natural-history field guide: sage paper, serif country names under a letterspaced eyebrow label, soft 20px corners and pill buttons.",
        },
    ]
    return templates.TemplateResponse(
        request=request,
        name="design_mocks.html",
        context={"themes": themes},
    )


@app.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    index_html = FRONTEND_DIST / "index.html"
    if index_html.is_file():
        return FileResponse(index_html)
    # Backend-only fallback when the frontend hasn't been built.
    try:
        countries = services.start_game(db)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"countries": countries},
    )
