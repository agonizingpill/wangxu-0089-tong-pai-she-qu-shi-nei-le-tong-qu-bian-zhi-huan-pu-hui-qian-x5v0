"""Expose witnessed actual voice assignment and final print receipts."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import partbooks, prints

router = APIRouter(tags=["Voice receipts and authorized print"])


@router.post("/rehearsals/{code}/voices", status_code=201)
def prepare(code: str, form: partbooks.PartForm, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return partbooks.assign(conn, code, form, actor["username"])


@router.get("/rehearsals/{code}/voices")
def actual(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return {"voices": partbooks.assignments(conn, code)}


@router.post("/rehearsals/{code}/print", status_code=201)
def freeze(code: str, form: prints.PrintForm, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return prints.print_pack(conn, code, form, actor["username"])


@router.get("/rehearsals/{code}/print")
def archive(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return prints.receipt(conn, code)
