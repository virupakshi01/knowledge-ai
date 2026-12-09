from fastapi import FastAPI

from app.core.config import get_settings

app = FastAPI(title=get_settings().app_name)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "app_name": get_settings().app_name, "app_env": get_settings().app_env}
