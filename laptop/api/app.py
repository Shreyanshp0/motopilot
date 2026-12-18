"""FastAPI application factory for the MotoPilot Fedora agent."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from laptop.api.dependencies import AppContainer, build_container
from laptop.api.middleware.authentication import AuthAndSizeMiddleware
from laptop.api.routes import approvals, health, mobile, objectives, plans, tasks, workers


def create_app(
    config_dir: Path | str = Path("configs"),
    db_path: Path | str = Path("data/motopilot.db"),
    api_token: str | None = None,
    container: AppContainer | None = None,
) -> FastAPI:
    """Create and configure the MotoPilot FastAPI application."""
    resolved = container or build_container(config_dir=config_dir, db_path=db_path)

    app = FastAPI(
        title="MotoPilot Fedora Agent",
        version="0.1.0",
        description="Controlled local Linux automation & diagnostics API",
    )
    app.state.container = resolved
    app.add_middleware(
        AuthAndSizeMiddleware,
        require_auth=resolved.config.permissions.server.require_auth,
        api_token=api_token,
    )

    app.include_router(health.router)
    app.include_router(workers.router)
    app.include_router(tasks.router)
    app.include_router(approvals.router)
    app.include_router(mobile.router)
    app.include_router(objectives.router)
    app.include_router(plans.router)
    return app
