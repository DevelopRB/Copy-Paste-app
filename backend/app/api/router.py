from fastapi import APIRouter

from app.api import agents, attribution, auth, dashboard, events, nas, printers, reports, updates

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(agents.router)
api_router.include_router(events.router)
api_router.include_router(dashboard.router)
api_router.include_router(printers.router)
api_router.include_router(reports.router)
api_router.include_router(nas.router)
api_router.include_router(attribution.router)
api_router.include_router(updates.router)
