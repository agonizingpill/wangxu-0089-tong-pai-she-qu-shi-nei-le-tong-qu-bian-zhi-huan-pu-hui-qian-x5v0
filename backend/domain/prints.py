"""Freeze the exact ranked arrangement after voice and authorization coverage."""
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.partbooks import assignments
from domain.rankings import result
from domain.rehearsals import working
from domain.scores import Ref, edition, permission


class PrintForm(BaseModel):
    edition_code: Ref
    ranking_id: int = Field(gt=0)
    release_ref: Ref


def receipt(conn, code):
    row = conn.execute("SELECT * FROM printed_rehearsals WHERE rehearsal_code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "No signed rehearsal print")
    return row


def print_pack(conn, code, form, actor):
    order = working(conn, code)
    fallback = result(conn, code, form.ranking_id)
    if fallback["ballot_revision"] != order["ballot_revision"]:
        raise DomainError(409, "A new ballot has made this ranking stale")
    if fallback["result"]["ranked"][0]["code"] != form.edition_code:
        raise DomainError(409, "Only the current top-ranked arrangement can be selected")
    edition_info = edition(conn, form.edition_code)
    required = set(order["required_voices"])
    covered = {book["voice"]: book for book in assignments(conn, code) if form.edition_code in book["part_map"]}
    missing = sorted(required - (set(edition_info["covered_voices"]) & set(covered)))
    if missing:
        raise DomainError(409, "Actual coverage missing for voices: " + ", ".join(missing))
    if any(book["confirmed_by"] == actor for book in covered.values()):
        raise DomainError(409, "Print signoff needs a supervisor independent of part preparation")
    grant = permission(conn, form.edition_code, order["scheduled_at"])
    details = {"permission_ref": grant["permission_ref"], "notation_ref": edition_info["notation_ref"],
               "part_receipts": {name: covered[name]["part_map"][form.edition_code] for name in sorted(required)},
               "ranking_digest": fallback["training_digest"]}
    return conn.execute(
        "INSERT INTO printed_rehearsals(rehearsal_code,edition_code,ranking_id,release_ref,signed_by,evidence) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, form.edition_code, form.ranking_id, form.release_ref, actor, Jsonb(details)),
    ).fetchone()
