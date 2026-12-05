"""Learn evaluator reliability, rank the slate and pin it to the ballot revision."""
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json

from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain.rehearsals import working
from domain.scores import Ref


class AnchorForm(BaseModel):
    code: Ref
    evaluator_code: Ref
    expected: list[Ref] = Field(min_length=2, max_length=10)
    observed: list[Ref] = Field(min_length=2, max_length=10)


def anchor(conn, form):
    if len(form.expected) != len(set(form.expected)) or len(set(form.observed)) != len(form.observed) or set(form.expected) != set(form.observed):
        raise DomainError(422, "Anchor must contain two complete rankings of the same distinct parts")
    return conn.execute("INSERT INTO evaluator_anchors VALUES (%s,%s,%s,%s) RETURNING *",
                        (form.code, form.evaluator_code, form.expected, form.observed)).fetchone()


def aggregate(ballots, anchors):
    totals, victories = Counter(), Counter()
    for entry in anchors:
        lookup = {code: i for i, code in enumerate(entry["observed"])}
        evaluator = entry["evaluator_code"]
        for earlier, later in combinations(entry["expected"], 2):
            totals[evaluator] += 1
            victories[evaluator] += lookup[earlier] < lookup[later]
    ranks = Counter()
    reliability = {}
    for item in ballots:
        voter = item["evaluator_code"]
        accuracy = (victories[voter] + 1) / (totals[voter] + 2)
        reliability[voter] = accuracy
        weight = .25 + .75 * accuracy
        for index, code in enumerate(item["ranking"]):
            ranks[code] += weight * (len(item["ranking"]) - index - 1)
    return {"ranked": [{"code": key, "borda": value} for key, value in
                       sorted(ranks.items(), key=lambda item: (-item[1], item[0]))],
            "reliability": reliability, "ballot_count": len(ballots), "anchor_count": len(anchors)}


def result(conn, code, ref):
    row = conn.execute("SELECT * FROM rehearsal_rankings WHERE rehearsal_code=%s AND id=%s", (code, ref)).fetchone()
    if row is None:
        raise DomainError(404, "Ranking snapshot not found for this rehearsal")
    return row


def queue(conn, code):
    group = working(conn, code)
    return enqueue(conn, "rank_arrangements", {"code": code, "revision": group["ballot_revision"]})


def calculate(conn, code, revision):
    group = working(conn, code)
    if group["ballot_revision"] != revision:
        raise DomainError(409, "The expected ballot revision changed during the request")
    votes = conn.execute("SELECT * FROM rehearsal_ballots WHERE rehearsal_code=%s ORDER BY evaluator_code",
                         (code,)).fetchall()
    if len(votes) < 2:
        raise DomainError(409, "Two independent listening ballots are required")
    anchors = conn.execute("SELECT * FROM evaluator_anchors ORDER BY code").fetchall()
    digest = sha256(json.dumps([votes, anchors], sort_keys=True).encode()).hexdigest()
    return conn.execute(
        "INSERT INTO rehearsal_rankings(rehearsal_code,ballot_revision,result,training_digest) "
        "VALUES (%s,%s,%s,%s) RETURNING *",
        (code, revision, Jsonb(aggregate(votes, anchors)), digest),
    ).fetchone()
