"""同晚配谱集成测试：真实 Postgres 事务、占谱互斥、整单退回、幂等重放与并发冲突。"""
import threading
from datetime import date, datetime, timezone

import psycopg
import pytest
from psycopg.types.json import Jsonb

from core.db import transaction
from core.errors import DomainError
from domain import allocations
from domain.allocations import AllocationBatchForm, AllocationRequestForm, CopyForm

EVENT_DATE = date(2026, 12, 10)
WHEN = datetime(2026, 12, 10, 19, 0, tzinfo=timezone.utc)
VOICES = ("melody", "inner", "bass")


def make_piece_editions(conn, piece="PIECE-1", editions=("ED-A", "ED-B"), voices=VOICES):
    conn.execute("INSERT INTO fictional_pieces VALUES (%s,%s)", (piece, "测试虚构曲"))
    for code in editions:
        conn.execute("INSERT INTO score_editions VALUES (%s,%s,%s,%s)",
                     (code, piece, f"REF-{code}", list(voices)))


def make_rehearsal(conn, code, editions, voices=VOICES):
    conn.execute("INSERT INTO rehearsals(code,piece_code,scheduled_at,required_voices) VALUES (%s,%s,%s,%s)",
                 (code, "PIECE-1", WHEN, list(voices)))
    for edition_code in editions:
        conn.execute("INSERT INTO rehearsal_candidates VALUES (%s,%s)", (code, edition_code))


def make_ranking(conn, code, borda):
    ranked = [{"code": key, "borda": value}
              for key, value in sorted(borda.items(), key=lambda item: (-item[1], item[0]))]
    result = {"ranked": ranked, "reliability": {}, "ballot_count": 2, "anchor_count": 3}
    conn.execute(
        "INSERT INTO rehearsal_rankings(rehearsal_code,ballot_revision,result,training_digest) "
        "VALUES (%s,%s,%s,%s)",
        (code, 0, Jsonb(result), "a" * 64),
    )


def register_copies(edition_code, voices=VOICES):
    ids = {}
    with transaction() as conn:
        for voice in voices:
            ids[voice] = allocations.register_copy(conn, CopyForm(edition_code=edition_code, voice=voice), "admin")["id"]
    return ids


def build_world():
    with transaction() as conn:
        make_piece_editions(conn)
        make_rehearsal(conn, "RH-1", ("ED-A", "ED-B"))
        make_rehearsal(conn, "RH-2", ("ED-A", "ED-B"))
        make_ranking(conn, "RH-1", {"ED-A": 10.0, "ED-B": 2.0})
        make_ranking(conn, "RH-2", {"ED-A": 8.0, "ED-B": 7.0})
    copies_a = register_copies("ED-A")
    copies_b = register_copies("ED-B")
    return copies_a, copies_b


def batch_form(*pairs, day=EVENT_DATE):
    return AllocationBatchForm(
        event_date=day,
        requests=[AllocationRequestForm(rehearsal_code=code, preferred_edition=edition)
                  for code, edition in pairs],
    )


def submit(form, actor="operator"):
    with transaction() as conn:
        return allocations.submit(conn, form, actor)


def test_happy_path_lends_whole_sets_and_keeps_a_copy_trail(db):
    copies_a, copies_b = build_world()
    batch, outcome = submit(batch_form(("RH-1", "ED-A"), ("RH-2", "ED-B")))
    assert outcome == "accepted"
    decision = batch["decision"]
    assert {entry["rehearsal_code"] for entry in decision["served"]} == {"RH-1", "RH-2"}
    assert decision["concessions"] == []

    with transaction() as conn:
        copy_ref = conn.execute("SELECT copy_ref FROM part_copies WHERE id=%s",
                                (copies_a["melody"],)).fetchone()["copy_ref"]
        trail = allocations.copy_trail(conn, copy_ref)
    assert trail["lending_trail"][0]["rehearsal_code"] == "RH-1"
    assert trail["lending_trail"][0]["event_date"] == EVENT_DATE

    with transaction() as conn:
        detail = allocations.batch(conn, batch["id"])
    assert len(detail["lines"]) == 6
    assert {line["copy_id"] for line in detail["lines"]} == set(copies_a.values()) | set(copies_b.values())


def test_contended_night_maximizes_started_rehearsals_and_explains_concession(db):
    build_world()
    batch, outcome = submit(batch_form(("RH-1", "ED-A"), ("RH-2", "ED-A")))
    assert outcome == "accepted"
    decision = batch["decision"]
    served = {entry["rehearsal_code"]: entry["edition_code"] for entry in decision["served"]}
    assert len(served) == 2 and set(served) == {"RH-1", "RH-2"}
    assert served["RH-1"] == "ED-A"
    assert served["RH-2"] == "ED-B"
    concession = decision["concessions"][0]
    assert concession["rehearsal_code"] == "RH-2"
    assert concession["yielded_edition"] == "ED-A"
    holder = next(item for item in concession["copy_beneficiaries"]
                  if item["lent_to_rehearsal"] == "RH-1")
    assert holder["used_in_edition"] == "ED-A"
    assert decision["tie_break"]["served_count"] == 2
    assert decision["tie_break"]["max_regret"] > 0


def test_whole_batch_is_returned_when_one_rehearsal_cannot_assemble(db):
    copies_a, _ = build_world()
    with transaction() as conn:
        make_rehearsal(conn, "RH-3", ("ED-A",))
        make_ranking(conn, "RH-3", {"ED-A": 5.0})

    first, first_outcome = submit(batch_form(("RH-1", "ED-A"), ("RH-2", "ED-B")))
    assert first_outcome == "accepted"

    rejected, outcome = submit(batch_form(("RH-3", "ED-A")))
    assert outcome == "rejected"
    assert rejected["decision"]["served"] == []
    unserved = rejected["decision"]["unserved"][0]
    assert unserved["rehearsal_code"] == "RH-3"
    assert unserved["blocked_by_earlier_lending"][0]["edition_code"] == "ED-A"
    assert set(unserved["blocked_by_earlier_lending"][0]["blocking_copy_ids"]) == set(copies_a.values())

    with transaction() as conn:
        stored = allocations.batch(conn, rejected["id"])
        copy_ref = conn.execute("SELECT copy_ref FROM part_copies WHERE id=%s",
                                (copies_a["bass"],)).fetchone()["copy_ref"]
        trail = allocations.copy_trail(conn, copy_ref)
    assert stored["status"] == "rejected"
    assert stored["lines"] == []
    assert [line["rehearsal_code"] for line in trail["lending_trail"]] == ["RH-1"]


def test_retry_of_accepted_batch_is_idempotent_and_reuses_the_same_batch(db):
    build_world()
    form = batch_form(("RH-1", "ED-A"), ("RH-2", "ED-B"))
    first, first_outcome = submit(form)
    assert first_outcome == "accepted"
    second, second_outcome = submit(form)
    assert second_outcome == "replayed"
    assert second["id"] == first["id"]

    with transaction() as conn:
        night = allocations.night_batches(conn, EVENT_DATE)
        detail = allocations.batch(conn, first["id"])
    accepted = [item for item in night["batches"] if item["status"] == "accepted"]
    assert len(accepted) == 1
    assert len(detail["lines"]) == 6


def test_concurrent_conflicting_submissions_serialize_without_double_lending(db):
    build_world()
    form = batch_form(("RH-1", "ED-A"), ("RH-2", "ED-A"))
    results, errors = [], []

    def worker():
        try:
            results.append(submit(form))
        except Exception as exc:  # pragma: no cover - 并发失败时暴露原因
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(outcome for _, outcome in results) == ["accepted", "replayed"]
    assert results[0][0]["id"] == results[1][0]["id"]
    with transaction() as conn:
        total_lines = conn.execute("SELECT count(*) AS n FROM allocation_lines").fetchone()["n"]
        distinct_copies = conn.execute(
            "SELECT count(DISTINCT copy_id) AS n FROM allocation_lines"
        ).fetchone()["n"]
    assert total_lines == distinct_copies == 6


def test_preferred_edition_must_be_rankable_and_assemblable(db):
    build_world()
    with pytest.raises(DomainError) as missing:
        submit(batch_form(("RH-1", "ED-GHOST")))
    assert missing.value.status == 409

    with pytest.raises(DomainError) as wrong_day:
        submit(batch_form(("RH-1", "ED-A"), day=date(2026, 12, 11)))
    assert wrong_day.value.status == 409


def test_repeated_rehearsal_in_one_batch_is_rejected(db):
    build_world()
    with pytest.raises(DomainError) as exc:
        submit(batch_form(("RH-1", "ED-A"), ("RH-1", "ED-B")))
    assert exc.value.status == 422


def test_already_served_rehearsal_cannot_be_lent_again(db):
    build_world()
    assert submit(batch_form(("RH-1", "ED-A"), ("RH-2", "ED-B")))[1] == "accepted"
    with pytest.raises(DomainError) as exc:
        submit(batch_form(("RH-1", "ED-A")))
    assert exc.value.status == 409
    # 失败的整单没有留下任何占谱
    with transaction() as conn:
        assert conn.execute("SELECT count(*) AS n FROM allocation_lines").fetchone()["n"] == 6


def test_rejected_fingerprint_can_be_resubmitted_once_copies_free_again(db):
    build_world()
    with transaction() as conn:
        # RH-3 只有 ED-A 一个候选：ED-A 被占后无备选，必然整单退回
        make_rehearsal(conn, "RH-3", ("ED-A",))
        make_ranking(conn, "RH-3", {"ED-A": 6.0})

    # 先让 RH-1 占走 ED-A 整套；RH-3 想要 ED-A -> 整单退回（rejected 不占指纹）
    assert submit(batch_form(("RH-1", "ED-A")))[1] == "accepted"
    form = batch_form(("RH-3", "ED-A"))
    rejected, outcome = submit(form)
    assert outcome == "rejected"

    # 同样内容再提一次：仍是新的退回单（rejected 不参与幂等）
    again, outcome = submit(form)
    assert outcome == "rejected" and again["id"] != rejected["id"]

    # 释放 RH-1 占用的谱后，同一指纹首次被接受；此后重试才走幂等重放
    with transaction() as conn:
        conn.execute("TRUNCATE allocation_lines, allocation_sets, allocation_batches RESTART IDENTITY CASCADE")
    accepted, outcome = submit(form)
    assert outcome == "accepted"
    replayed, outcome = submit(form)
    assert outcome == "replayed" and replayed["id"] == accepted["id"]

    with transaction() as conn:
        night = allocations.night_batches(conn, EVENT_DATE)
    assert [b["status"] for b in night["batches"]] == ["accepted"]


def test_route_paths_are_mounted_with_role_guards():
    # 不启动 HTTP 服务，直接核对 OpenAPI 路由表与依赖角色
    from main import app

    paths = {route.path: route for route in app.routes}
    assert "/allocation-batches" in paths and "/part-copies" in paths
    submit_route = paths["/allocation-batches"]
    dependencies = [dep.call.__name__ for dep in submit_route.dependant.dependencies]
    assert "permitted" in dependencies
