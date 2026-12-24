from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import DbSession
from app.api.routes import auth, conversations, departments, documents, insights, users
from app.core.config import get_settings
from app.core.errors import AppError

app = FastAPI(title=get_settings().app_name)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(departments.router)
app.include_router(documents.router)
app.include_router(conversations.router)
app.include_router(insights.router)


@app.exception_handler(AppError)
def handle_app_errors(request: Request, exc: AppError) -> JSONResponse:
    """Tuen service errors (NotFound...) into JSON res"""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/health")
def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "app_name": get_settings().app_name, "app_env": get_settings().app_env}


@app.get("/health/db")
def health_check_db(db: DbSession) -> dict[str, str]:  # noqa: B008
    db.execute(text("SELECT 1"))
    return {
        "database": "ok",
        "app_name": get_settings().app_name,
        "app_env": get_settings().app_env,
    }
