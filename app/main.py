from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app import services
from app.db import SessionLocal, get_db, init_db
from app.routers.africa import router as africa_router
from app.routers.daily import router as daily_router
from app.routers.game import router as game_router
from app.routers.internal import router as internal_router
from app.routers.scores import router as scores_router
from app.routers.telemetry import router as telemetry_router
from app.seed import backfill_africa, backfill_continents, seed_countries_if_empty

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
        backfill_africa(db)
    finally:
        db.close()
    yield


app = FastAPI(title="pop-higher-or-lower", lifespan=lifespan)
app.include_router(scores_router)
app.include_router(game_router)
app.include_router(daily_router)
app.include_router(africa_router)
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


@app.get("/africa")
def africa_home():
    """Serve the SPA shell; the frontend renders the Africa game page
    when the path starts with /africa."""
    index_html = FRONTEND_DIST / "index.html"
    if index_html.is_file():
        return FileResponse(index_html)
    raise HTTPException(status_code=503, detail="frontend not built")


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
