"""同晚多场借谱：按加权听评推荐编制，整单提交、整单占谱或整单退回。"""
import json
from datetime import date as date_cls
from hashlib import sha256

from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import allocation_planner as planner
from domain.rehearsals import rehearsal
from domain.scores import Ref, Voice, edition

# 全局咨询锁：同晚配谱单在数据库层串行裁决，两人同时提交不会各占一半
ALLOCATION_LOCK = 884302


class CopyForm(BaseModel):
    edition_code: Ref
    voice: Voice


class AllocationRequestForm(BaseModel):
    rehearsal_code: Ref
    preferred_edition: Ref


class AllocationBatchForm(BaseModel):
    event_date: date_cls
    requests: list[AllocationRequestForm] = Field(min_length=1, max_length=20)


def register_copy(conn, form, actor):
    info = edition(conn, form.edition_code)
    if form.voice.value not in info["covered_voices"]:
        raise DomainError(409, "This edition has no such voice part to register")
    seq = conn.execute("SELECT coalesce(max(id), 0) + 1 AS next_id FROM part_copies").fetchone()["next_id"]
    copy_ref = f"COPY-{form.edition_code}-{form.voice.value}-{seq:04d}"
    return conn.execute(
        "INSERT INTO part_copies(edition_code,voice,copy_ref) VALUES (%s,%s,%s) RETURNING *",
        (form.edition_code, form.voice.value, copy_ref),
    ).fetchone()


def copies(conn, edition_code: str | None = None):
    if edition_code is None:
        return conn.execute("SELECT * FROM part_copies ORDER BY id").fetchall()
    return conn.execute("SELECT * FROM part_copies WHERE edition_code=%s ORDER BY id",
                        (edition_code,)).fetchall()


def _fingerprint(event_date, requests):
    payload = [event_date.isoformat(),
               sorted((r.rehearsal_code, r.preferred_edition) for r in requests)]
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _latest_ranking(conn, code):
    row = conn.execute(
        "SELECT * FROM rehearsal_rankings WHERE rehearsal_code=%s ORDER BY id DESC LIMIT 1",
        (code,),
    ).fetchone()
    if row is None:
        raise DomainError(409, f"Rehearsal {code} has no weighted listening ranking yet")
    return row


def _load_demands(conn, event_date, requests):
    demands = []
    seen = set()
    lent_rows = conn.execute(
        "SELECT copy_id FROM allocation_lines WHERE event_date=%s", (event_date,),
    ).fetchall()
    already_lent = {row["copy_id"] for row in lent_rows}
    for form in requests:
        code = form.rehearsal_code
        if code in seen:
            raise DomainError(422, f"Rehearsal {code} appears more than once in the same batch")
        seen.add(code)
        group = rehearsal(conn, code)
        if group["scheduled_at"].date() != event_date:
            raise DomainError(
                409, f"Rehearsal {code} is not scheduled on {event_date.isoformat()}",
            )
        if conn.execute("SELECT 1 FROM allocation_lines WHERE rehearsal_code=%s", (code,)).fetchone():
            raise DomainError(409, f"Rehearsal {code} already holds a lent set this night")
        ranking = _latest_ranking(conn, code)
        ranked = {entry["code"]: entry for entry in ranking["result"]["ranked"]}
        if form.preferred_edition not in ranked:
            raise DomainError(409, f"Preferred edition {form.preferred_edition} was not ranked for {code}")
        slate = {
            row["edition_code"] for row in conn.execute(
                "SELECT edition_code FROM rehearsal_candidates WHERE rehearsal_code=%s", (code,),
            ).fetchall()
        }
        required = set(group["required_voices"])
        options = []
        for edition_code in sorted(slate):
            info = edition(conn, edition_code)
            if not required <= set(info["covered_voices"]):
                continue  # 凑不齐本场所需声部的版本不能占谱
            rows = conn.execute(
                "SELECT id FROM part_copies WHERE edition_code=%s AND voice = ANY(%s) ORDER BY id",
                (edition_code, sorted(required)),
            ).fetchall()
            if len(rows) != len(required):
                continue  # 库里没有整套物理分谱册，无法借出
            copy_ids = frozenset(row["id"] for row in rows)
            blocking = tuple(sorted(copy_ids & already_lent))
            score = float(ranked[edition_code]["borda"])
            top_score = float(ranking["result"]["ranked"][0]["borda"])
            normalized = 1.0 if top_score <= 0 else round(score / top_score, 12)
            options.append(planner.Option(
                edition_code=edition_code, copy_ids=copy_ids, score=score,
                normalized=normalized, is_preferred=(edition_code == form.preferred_edition),
                blocked=bool(blocking), blocking_copy_ids=blocking,
            ))
        if not any(option.is_preferred for option in options):
            raise DomainError(
                409,
                f"Preferred edition {form.preferred_edition} cannot be assembled for {code}: "
                "a required voice part is not covered or no complete physical copy is held",
            )
        demands.append(planner.Demand(
            rehearsal_code=code, preferred_edition=form.preferred_edition,
            options=tuple(options),
        ))
    return demands


def _persist_batch(conn, event_date, status, fingerprint, decision, requests, actor):
    batch = conn.execute(
        "INSERT INTO allocation_batches(event_date,status,fingerprint,decision,created_by) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING *",
        (event_date, status, fingerprint, Jsonb(decision), actor),
    ).fetchone()
    if status == "accepted":
        for entry in decision["served"]:
            allocation_set = conn.execute(
                "INSERT INTO allocation_sets(batch_id,event_date,rehearsal_code,edition_code) "
                "VALUES (%s,%s,%s,%s) RETURNING id",
                (batch["id"], event_date, entry["rehearsal_code"], entry["edition_code"]),
            ).fetchone()
            copy_rows = conn.execute(
                "SELECT id, voice FROM part_copies WHERE id = ANY(%s) ORDER BY voice",
                (entry["copy_ids"],),
            ).fetchall()
            with conn.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO allocation_lines"
                    "(set_id,event_date,rehearsal_code,edition_code,voice,copy_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s)",
                    [(allocation_set["id"], event_date, entry["rehearsal_code"],
                      entry["edition_code"], copy["voice"], copy["id"]) for copy in copy_rows],
                )
    return batch


def submit(conn, form, actor):
    event_date = form.event_date
    fingerprint = _fingerprint(event_date, form.requests)
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (ALLOCATION_LOCK,))
    existing = conn.execute(
        "SELECT * FROM allocation_batches WHERE event_date=%s AND fingerprint=%s AND status='accepted'",
        (event_date, fingerprint),
    ).fetchone()
    if existing is not None:
        # 重试已领的单：不重复占谱，凭原单直接取回
        return existing, "replayed"

    demands = _load_demands(conn, event_date, form.requests)
    served_count, chosen, summary = planner.plan(demands)
    explanation = planner.explain(demands, chosen)
    decision = {
        "event_date": event_date.isoformat(),
        "tie_break": {
            "rule": "maximize served rehearsals, then maximize sum of normalized Borda scores, "
                    "then minimize the largest regret versus each rehearsal's own preferred edition",
            **summary,
        },
        **explanation,
        "requests": [r.model_dump() for r in sorted(form.requests, key=lambda r: r.rehearsal_code)],
    }
    if served_count == len(demands):
        batch = _persist_batch(conn, event_date, "accepted", fingerprint, decision, form.requests, actor)
        return batch, "accepted"

    # 缺一本就整单退回：本单一本谱都不占，仅留 rejected 痕迹说明冲突。
    # 这里不抛异常——路由在事务提交后再回 409，保证退回记录可查。
    decision["rejection_reason"] = (
        f"Only {served_count} of {len(demands)} rehearsals could start; the whole batch is returned "
        "because at least one requested rehearsal cannot be fully assembled tonight"
    )
    batch = _persist_batch(conn, event_date, "rejected", fingerprint, decision, form.requests, actor)
    return batch, "rejected"


def batch(conn, batch_id):
    row = conn.execute("SELECT * FROM allocation_batches WHERE id=%s", (batch_id,)).fetchone()
    if row is None:
        raise DomainError(404, "Allocation batch not found")
    row = dict(row)
    row["sets"] = conn.execute(
        "SELECT * FROM allocation_sets WHERE batch_id=%s ORDER BY rehearsal_code",
        (batch_id,),
    ).fetchall()
    row["lines"] = conn.execute(
        "SELECT l.* FROM allocation_lines l JOIN allocation_sets s ON s.id = l.set_id "
        "WHERE s.batch_id=%s ORDER BY l.rehearsal_code, l.voice",
        (batch_id,),
    ).fetchall()
    return row


def night_batches(conn, event_date):
    rows = conn.execute(
        "SELECT * FROM allocation_batches WHERE event_date=%s ORDER BY id", (event_date,),
    ).fetchall()
    return {"event_date": event_date, "batches": rows}


def copy_trail(conn, copy_ref):
    copy_row = conn.execute("SELECT * FROM part_copies WHERE copy_ref=%s", (copy_ref,)).fetchone()
    if copy_row is None:
        raise DomainError(404, "Part copy not found")
    lines = conn.execute(
        "SELECT l.event_date, l.rehearsal_code, l.edition_code, l.voice, s.batch_id, b.status "
        "FROM allocation_lines l "
        "JOIN allocation_sets s ON s.id = l.set_id "
        "JOIN allocation_batches b ON b.id = s.batch_id "
        "WHERE l.copy_id=%s ORDER BY l.event_date, s.batch_id",
        (copy_row["id"],),
    ).fetchall()
    return {"copy": copy_row, "lending_trail": lines}
