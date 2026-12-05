"""Expose fictional piece edition and rights inventory."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import scores

router = APIRouter(tags=["Original score editions and permissions"])


@router.post("/pieces", status_code=201)
def create(form: scores.PieceForm, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return conn.execute("INSERT INTO fictional_pieces VALUES (%s,%s) RETURNING *",
                            (form.code, form.title)).fetchone()


@router.post("/pieces/{code}/editions", status_code=201)
def arrange(code: str, form: scores.EditionForm, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        scores.piece(conn, code)
        return conn.execute("INSERT INTO score_editions VALUES (%s,%s,%s,%s) RETURNING *",
                            (form.code, code, form.notation_ref, sorted(v.value for v in form.covered_voices))).fetchone()


@router.get("/pieces/{code}")
def index(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return {**scores.piece(conn, code), "editions": conn.execute(
            "SELECT * FROM score_editions WHERE piece_code=%s ORDER BY code", (code,),
        ).fetchall()}


@router.post("/editions/{code}/permissions", status_code=201)
def grant(code: str, form: scores.GrantForm, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return scores.append_grant(conn, code, form, actor["username"])
