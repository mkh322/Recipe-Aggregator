from pathlib import Path
from contextlib import asynccontextmanager
import logging
import os
from logging.handlers import RotatingFileHandler
from fastapi import FastAPI, Request, UploadFile, File, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from .database import get_db, ROOT, UPLOADS_DIR, LOGS_DIR
from .auth import get_current_user, IS_PRODUCTION
import uuid
from .routers import users, recipes, shopping, profile, admin

log_dir=LOGS_DIR;log_dir.mkdir(parents=True, exist_ok=True)
handler=RotatingFileHandler(log_dir/"module.log",maxBytes=5*1024*1024,backupCount=3,encoding="utf-8")
logging.basicConfig(level=logging.INFO,format="%(asctime)s.%(msecs)03d | %(levelname)s | %(name)s | %(message)s",datefmt="%Y-%m-%d %H:%M:%S",handlers=[handler])
logger=logging.getLogger("RecipeAggregator")
@asynccontextmanager
async def lifespan(app: FastAPI):
    db=get_db()
    try:
        db.execute("SELECT 1")
        logger.info("Приложение запущено; база данных доступна")
    finally:
        db.close()
    yield
    logger.info("Приложение остановлено")

app=FastAPI(title="RecipeAggregator API",version="1.0.0",description="REST API агрегатора рецептов и списков покупок",lifespan=lifespan)

DEFAULT_LOCAL_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5500",
    "http://localhost:5500",
]


def get_allowed_origins():
    raw_origins = os.getenv("RECIPE_ALLOWED_ORIGINS") or os.getenv("CORS_ORIGINS")
    if raw_origins:
        origins = [origin.strip().rstrip("/") for origin in raw_origins.split(",") if origin.strip()]
        if "*" in origins:
            raise RuntimeError("Wildcard CORS origins are not allowed")
        return origins
    return [] if IS_PRODUCTION else DEFAULT_LOCAL_ORIGINS


app.add_middleware(CORSMiddleware,allow_origins=get_allowed_origins(),allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
for r in (users.router,recipes.router,shopping.router,profile.router,admin.router):app.include_router(r)

@app.exception_handler(RequestValidationError)
async def validation_error(request:Request,exc:RequestValidationError):
 logger.warning("Некорректные данные запроса: %s",request.url.path)
 return JSONResponse(status_code=400,content={"detail":"Некорректные данные","errors":[{"field":".".join(str(x) for x in e['loc']),"message":e['msg']} for e in exc.errors()]})

@app.exception_handler(Exception)
async def unexpected_error(request:Request,exc:Exception):
 logger.exception("Внутренняя ошибка при обработке %s",request.url.path)
 return JSONResponse(status_code=500,content={"detail":"Внутренняя ошибка сервера"})

@app.get("/api/health")
def health():
 db=get_db()
 try:return {"status":"ok","database":"connected"}
 finally:db.close()

@app.post("/api/upload-image")
async def upload_image(file: UploadFile = File(...), user=Depends(get_current_user)):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(400, "Можно загружать только изображения")
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(400, "Размер изображения не должен превышать 5 МБ")
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}.get(file.content_type)
    if not ext:
        raise HTTPException(400, "Поддерживаются JPG, PNG, WEBP и GIF")
    uploads = UPLOADS_DIR
    uploads.mkdir(parents=True, exist_ok=True)
    filename = uuid.uuid4().hex + ext
    (uploads / filename).write_bytes(content)
    logger.info("Пользователь %s загрузил изображение %s", user["UserID"], filename)
    return {"url": "/static/uploads/" + filename}


API_NOT_FOUND_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


@app.api_route("/api", methods=API_NOT_FOUND_METHODS)
def api_root_not_found():
    return JSONResponse(status_code=404, content={"detail": "API route not found"})


@app.api_route("/api/{path:path}", methods=API_NOT_FOUND_METHODS)
def api_not_found(path: str):
    return JSONResponse(status_code=404, content={"detail": "API route not found"})


frontend=ROOT/"frontend"
app.mount("/static/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")
app.mount("/static",StaticFiles(directory=frontend),name="static")
@app.get("/{path:path}")
def web(path:str):
 target=frontend/path if path else frontend/"index.html"
 if target.is_file() and frontend in target.resolve().parents:return FileResponse(target)
 return FileResponse(frontend/"index.html")
