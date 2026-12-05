"""Require separately assigned musicians and actual part receipt references."""
from pydantic import BaseModel
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.rehearsals import candidates, working
from domain.scores import Ref, Voice, edition


class PartForm(BaseModel):
    voice: Voice
    player_ref: Ref
    part_map: dict[Ref, Ref]


def assignments(conn, code):
    return conn.execute("SELECT * FROM actual_voice_parts WHERE rehearsal_code=%s ORDER BY voice", (code,)).fetchall()


def assign(conn, code, form, actor):
    stage = working(conn, code)
    if form.voice not in stage["required_voices"]:
        raise DomainError(409, "This voice is outside the announced ensemble")
    if not form.part_map or not set(form.part_map) <= set(candidates(conn, code)):
        raise DomainError(409, "Printed parts must refer to this scheduled edition slate")
    if any(form.voice not in edition(conn, key)["covered_voices"] for key in form.part_map):
        raise DomainError(409, "The actual part is not in the indicated edition")
    return conn.execute("INSERT INTO actual_voice_parts VALUES (%s,%s,%s,%s,%s) RETURNING *",
                        (code, form.voice.value, form.player_ref, actor, Jsonb(form.part_map))).fetchone()
