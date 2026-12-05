"""Record original fictional editions and exact authorisation windows."""
from enum import StrEnum
from typing import Annotated
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from core.errors import DomainError

Ref = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{3,35}$")]


class Voice(StrEnum):
    MELODY = "melody"
    INNER = "inner"
    BASS = "bass"
    PULSE = "pulse"


class PieceForm(BaseModel):
    code: Ref
    title: str = Field(min_length=3, max_length=96)


class EditionForm(BaseModel):
    code: Ref
    notation_ref: Ref
    covered_voices: set[Voice] = Field(min_length=1)


class GrantForm(BaseModel):
    permission_ref: Ref
    approved: bool = True
    valid_from: AwareDatetime
    valid_until: AwareDatetime


def piece(conn, code):
    row = conn.execute("SELECT * FROM fictional_pieces WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Original rehearsal piece not found")
    return row


def edition(conn, code, *, lock=False):
    query = "SELECT * FROM score_editions WHERE code=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Arrangement edition not found")
    return row


def append_grant(conn, code, form, actor):
    edition(conn, code, lock=True)
    if form.valid_from >= form.valid_until:
        raise DomainError(422, "Permission interval must be positive")
    return conn.execute(
        "INSERT INTO edition_authorizations(edition_code,permission_ref,approved,valid_from,valid_until,registered_by) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, form.permission_ref, form.approved, form.valid_from, form.valid_until, actor),
    ).fetchone()


def permission(conn, code, date):
    edition(conn, code, lock=True)
    row = conn.execute(
        "SELECT * FROM edition_authorizations WHERE edition_code=%s ORDER BY id DESC LIMIT 1", (code,),
    ).fetchone()
    if not row or not row["approved"] or not row["valid_from"] <= date < row["valid_until"]:
        raise DomainError(409, "The exact edition needs current written authorization covering this rehearsal")
    return row
