"""Mount the original score catalog, ensemble voting and authorised rehearsal print."""
from fastapi import APIRouter

from domain import allocation_routes, print_routes, rehearsal_routes, score_routes

router = APIRouter()
for module in (score_routes, rehearsal_routes, print_routes, allocation_routes):
    router.include_router(module.router)
