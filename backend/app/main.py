from fastapi import Depends, FastAPI
from pytest import Session
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_db

app = FastAPI(title=get_settings().app_name)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "app_name": get_settings().app_name, "app_env": get_settings().app_env}


@app.get("/health/db")
def health_check_db(db: Session = Depends(get_db)) -> dict[str, str]:  # noqa: B008
    db.execute(text("SELECT 1"))
    return {
        "database": "ok",
        "app_name": get_settings().app_name,
        "app_env": get_settings().app_env,
    }
