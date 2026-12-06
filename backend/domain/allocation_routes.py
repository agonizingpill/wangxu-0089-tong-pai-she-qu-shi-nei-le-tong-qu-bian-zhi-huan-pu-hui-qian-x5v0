"""同晚借谱接口：物理分谱册登记、整单配谱与按单/按册查询去向。"""
from datetime import date as date_cls

from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain import allocations

router = APIRouter(tags=["Same-night score allocation"])


@router.post("/part-copies", status_code=201)
def register_copy(form: allocations.CopyForm, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return allocations.register_copy(conn, form, actor["username"])


@router.get("/part-copies")
def list_copies(edition_code: str | None = None, _actor=Depends(allow())):
    with transaction() as conn:
        return {"copies": allocations.copies(conn, edition_code)}


@router.get("/part-copies/{copy_ref}/trail")
def copy_trail(copy_ref: str, _actor=Depends(allow())):
    with transaction() as conn:
        return allocations.copy_trail(conn, copy_ref)


@router.post("/allocation-batches", status_code=201)
def submit_batch(form: allocations.AllocationBatchForm, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        batch, outcome = allocations.submit(conn, form, actor["username"])
    if outcome == "rejected":
        # 事务已提交，rejected 批次留痕可查；整单未占任何谱
        raise DomainError(409, "Conflicting allocation batch returned without lending any score",
                          extra={"batch_id": batch["id"], "allocation_decision": batch["decision"]})
    return {"outcome": outcome, "batch": batch}


@router.get("/allocation-batches/{batch_id}")
def get_batch(batch_id: int, _actor=Depends(allow())):
    with transaction() as conn:
        return allocations.batch(conn, batch_id)


@router.get("/allocation-batches")
def get_night(event_date: date_cls, _actor=Depends(allow())):
    with transaction() as conn:
        return allocations.night_batches(conn, event_date)
