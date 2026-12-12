from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates

from app.db import init_db
from app.routers.scores import router as scores_router

BASE_DIR = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="pop-higher-or-lower", lifespan=lifespan)
app.include_router(scores_router)
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/")
def hello_world(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"message": "Hello, from Sawyer."},
    )
