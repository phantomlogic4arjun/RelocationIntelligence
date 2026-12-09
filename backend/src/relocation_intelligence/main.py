from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from relocation_intelligence.api.geographies import router as geography_router
from relocation_intelligence.api.geography_relationships import (
    router as geography_relationships_router,
)
from relocation_intelligence.api.health import router as health_router
from relocation_intelligence.api.investigations import router as investigations_router
from relocation_intelligence.api.llm import router as llm_router
from relocation_intelligence.config.settings import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(investigations_router)
    application.include_router(llm_router)
    application.include_router(health_router)
    application.include_router(geography_router)
    application.include_router(geography_relationships_router)
    return application


app = create_app()
