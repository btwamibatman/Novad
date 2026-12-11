from fastapi import APIRouter

from app.api.routes import ai_analysis, auth, cases, dashboard, documents, feedback, library, session, tools

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(session.router, prefix="/session", tags=["session"])
api_router.include_router(documents.router, prefix="/documents", tags=["documents"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(tools.router, prefix="/tools", tags=["tools"])
api_router.include_router(ai_analysis.router, prefix="/ai", tags=["protected-ai"])
api_router.include_router(library.router, prefix="/library", tags=["library"])
api_router.include_router(cases.router, prefix="/cases", tags=["cases"])
api_router.include_router(feedback.router, prefix="/feedback", tags=["feedback"])
