import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import re

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from .aids import router as aids_router

from .api import LoginAttempts, router
from .credentials import router as credentials_router
from .db import ROOT, default_data_dir, make_engine, migrate
from .embeddings import router as embeddings_router
from .feed_api import router as feed_router
from .feeds import run_due_feed
from .knowledge_api import router as knowledge_router
from .knowledge_catalog import router as catalog_router
from .material_api import router as materials_router
from .members import router as members_router
from .planning_api import router as planning_router
from .monitor import monitor_forever
from .sharing import router as sharing_router
from .teaching_api import router as teaching_router


def create_app(data_dir: Path, site: Path = ROOT / "frontend" / "dist",
               allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost"), require_initialized: bool = False) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        data_dir.mkdir(parents=True, exist_ok=True)
        app.state.engine = make_engine(data_dir)
        app.state.login_attempts = LoginAttempts()
        stop = asyncio.Event()
        watch = None
        try:
            migrate(app.state.engine)
            if require_initialized:
                with app.state.engine.connect() as connection:
                    if not connection.exec_driver_sql("SELECT id FROM accounts WHERE id = 1 AND enabled = 1").first():
                        raise RuntimeError("请先在回环地址启动并建立主账号，再启用对外监听。")
            watch = asyncio.create_task(monitor_forever(app.state.engine, stop, run_due_feed))
            yield
        finally:
            stop.set()
            if watch:
                await watch
            app.state.engine.dispose()

    app = FastAPI(title="EduCraft", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(router)
    app.include_router(credentials_router)
    app.include_router(embeddings_router)
    app.include_router(members_router)
    app.include_router(knowledge_router)
    app.include_router(feed_router)
    app.include_router(catalog_router)
    app.include_router(planning_router)
    app.include_router(materials_router)
    app.include_router(aids_router)
    app.include_router(sharing_router)
    app.include_router(teaching_router)

    @app.middleware("http")
    async def local_request(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            expected = f"{request.url.scheme}://{request.headers.get('host')}"
            if (origin and origin != expected) or request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse(status_code=403, content={"detail": "请求必须来自此工作台。"})
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'; object-src 'none'"
        )
        if not request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))

    @app.exception_handler(RequestValidationError)
    async def invalid_input(_request: Request, _error: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "填写内容有误，请检查网址、必填项及长度。"})

    default_workspace = data_dir.resolve() == default_data_dir().resolve() and not require_initialized

    @app.get("/api/health")
    def health():
        return JSONResponse({"service": "educraft", "status": "ready"},
                            headers={"X-EduCraft-Workspace": "default"} if default_workspace else None)

    if (site / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=site / "assets"), name="assets")

    @app.get("/")
    def home():
        index = site / "index.html"
        if index.is_file():
            return FileResponse(index)
        return PlainTextResponse("界面尚未构建，请运行 Start-EduCraft.cmd。", status_code=503)

    return app


def main():
    parser = argparse.ArgumentParser(description="EduCraft local server")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    parser.add_argument("--listen", default="127.0.0.1")
    parser.add_argument("--public-host", action="append", default=[])
    parser.add_argument("--tls-certificate", type=Path)
    parser.add_argument("--tls-key", type=Path)
    args = parser.parse_args()
    if bool(args.tls_certificate) != bool(args.tls_key):
        parser.error("HTTPS 需要同时提供证书与私钥文件。")
    if args.listen != "127.0.0.1" and (not args.public_host or not args.tls_certificate):
        parser.error("对外监听需要 HTTPS 证书、私钥，以及允许的域名 --public-host。")
    if any(not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?", host) for host in args.public_host):
        parser.error("允许的主机请填写单独的域名，不含通配符、协议、端口和路径。")
    allowlist = tuple(dict.fromkeys(["127.0.0.1", "localhost", *(host.lower() for host in args.public_host)]))
    uvicorn.run(create_app(args.data_dir.resolve(), allowed_hosts=allowlist, require_initialized=args.listen != "127.0.0.1"),
                host=args.listen, port=args.port,
                ssl_certfile=str(args.tls_certificate) if args.tls_certificate else None,
                ssl_keyfile=str(args.tls_key) if args.tls_key else None,
                proxy_headers=False, access_log=False, server_header=False)


if __name__ == "__main__":
    main()
