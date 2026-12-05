"""Dispatch reliability-weighted ensemble ranking."""
from core.errors import DomainError
from domain.rankings import calculate


def run(conn, kind, payload):
    if kind == "rank_arrangements":
        return calculate(conn, payload["code"], payload["revision"])
    raise DomainError(422, "Unknown ensemble ranking task")
