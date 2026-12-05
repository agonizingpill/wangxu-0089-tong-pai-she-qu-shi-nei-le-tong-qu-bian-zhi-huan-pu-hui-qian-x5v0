"""Arrange the rehearsal slate and collect complete ballots for its fixed candidates."""
from pydantic import AwareDatetime, BaseModel, Field

from core.errors import DomainError
from domain.scores import Ref, Voice, edition, piece


class RehearsalForm(BaseModel):
    code: Ref
    piece_code: Ref
    scheduled_at: AwareDatetime
    required_voices: set[Voice] = Field(min_length=2)
    candidates: set[Ref] = Field(min_length=2, max_length=10)


class BallotForm(BaseModel):
    evaluator_code: Ref
    ranking: list[Ref] = Field(min_length=2, max_length=10)


def rehearsal(conn, code, *, lock=False):
    query = "SELECT * FROM rehearsals WHERE code=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Ensemble rehearsal not found")
    return row


def working(conn, code):
    group = rehearsal(conn, code, lock=True)
    if conn.execute("SELECT 1 FROM printed_rehearsals WHERE rehearsal_code=%s", (code,)).fetchone():
        raise DomainError(409, "The rehearsal print has been frozen")
    return group


def candidates(conn, code):
    return [row["edition_code"] for row in conn.execute(
        "SELECT edition_code FROM rehearsal_candidates WHERE rehearsal_code=%s ORDER BY edition_code", (code,),
    ).fetchall()]


def open_session(conn, form):
    piece(conn, form.piece_code)
    if any(edition(conn, code)["piece_code"] != form.piece_code for code in form.candidates):
        raise DomainError(409, "Every candidate edition must belong to this original piece")
    group = conn.execute(
        "INSERT INTO rehearsals(code,piece_code,scheduled_at,required_voices) VALUES (%s,%s,%s,%s) RETURNING *",
        (form.code, form.piece_code, form.scheduled_at, sorted(v.value for v in form.required_voices)),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO rehearsal_candidates VALUES (%s,%s)",
                           [(form.code, code) for code in sorted(form.candidates)])
    return {**group, "candidates": candidates(conn, form.code)}


def record(conn, code, form, actor):
    working(conn, code)
    slate = candidates(conn, code)
    if len(form.ranking) != len(slate) or set(form.ranking) != set(slate):
        raise DomainError(409, "Listening ballot must rank every current arrangement exactly once")
    ballot = conn.execute("INSERT INTO rehearsal_ballots VALUES (%s,%s,%s,%s) RETURNING *",
                          (code, form.evaluator_code, form.ranking, actor)).fetchone()
    conn.execute("UPDATE rehearsals SET ballot_revision=ballot_revision+1 WHERE code=%s", (code,))
    return ballot
