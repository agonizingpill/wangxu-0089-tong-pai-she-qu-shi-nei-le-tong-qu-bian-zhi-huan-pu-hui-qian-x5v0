"""Expose the current composition slate, independent ballots and the actual ranking."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import rankings, rehearsals

router = APIRouter(tags=["Rehearsal voting and arrangement ranking"])


@router.post("/rehearsals", status_code=201)
def plan(form: rehearsals.RehearsalForm, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return rehearsals.open_session(conn, form)


@router.get("/rehearsals/{code}")
def sheet(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return {**rehearsals.rehearsal(conn, code), "candidates": rehearsals.candidates(conn, code)}


@router.post("/evaluator-anchors", status_code=201)
def calibration(form: rankings.AnchorForm, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return rankings.anchor(conn, form)


@router.post("/rehearsals/{code}/ballots", status_code=201)
def vote(code: str, form: rehearsals.BallotForm, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return rehearsals.record(conn, code, form, actor["username"])


@router.post("/rehearsals/{code}/rankings", status_code=202)
def select(code: str, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return {"job": rankings.queue(conn, code)}


@router.get("/rehearsals/{code}/rankings/{ref}")
def ranking(code: str, ref: int, _actor=Depends(allow())):
    with transaction() as conn:
        return rankings.result(conn, code, ref)
