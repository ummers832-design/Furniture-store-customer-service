"""
家具门店智能客服 Demo - FastAPI 主入口
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import config
import db
import redis_client
from routes import chat, feedback, admin

WEB_DIR = Path(__file__).parent.parent / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动
    print(f"[startup] backend on {config.BACKEND_HOST}:{config.BACKEND_PORT}")
    print(f"[startup] connecting to PG: {config.PG_HOST}:{config.PG_PORT}/{config.PG_DB}")
    await db.init_pool()
    print("[startup] PG pool ready")

    print(f"[startup] connecting to Redis: {config.REDIS_HOST}:{config.REDIS_PORT}")
    await redis_client.init_client()
    pg_ok = await db.ping()
    redis_ok = await redis_client.ping()
    print(f"[startup] PG={'ok' if pg_ok else 'fail'} Redis={'ok' if redis_ok else 'fail'}")
    if not (pg_ok and redis_ok):
        print("[startup] ⚠️  PG/Redis 没全连上,部分接口会失败")

    yield

    # 关闭
    print("[shutdown] closing connections")
    await db.close_pool()
    await redis_client.close_client()


app = FastAPI(
    title="家具门店智能客服 Demo",
    version="0.4.0",
    lifespan=lifespan,
)

# 路由
app.include_router(chat.router)
app.include_router(feedback.router)
app.include_router(admin.router)


@app.get("/")
async def root():
    """聊天页"""
    index = WEB_DIR / "chat.html"
    if not index.exists():
        return JSONResponse({"status": "ok", "service": "furniture-cs-demo", "stage": "4-mock"})
    return FileResponse(index)


@app.get("/admin")
async def admin_page():
    """管理页"""
    p = WEB_DIR / "admin.html"
    if not p.exists():
        return JSONResponse({"error": "admin.html not found"}, status_code=404)
    return FileResponse(p)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


# 静态资源
if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host=config.BACKEND_HOST, port=config.BACKEND_PORT, reload=False)
