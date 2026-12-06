"""规划器纯函数测试：场数优先、归一化听分裁决、最大遗憾与让位说明。"""
from domain.allocation_planner import Demand, Option, explain, plan


def opt(edition, copy_ids, normalized, preferred=False):
    return Option(edition_code=edition, copy_ids=frozenset(copy_ids),
                  score=normalized * 10, normalized=normalized, is_preferred=preferred)


def test_serving_more_rehearsals_beats_higher_score():
    # A、B 抢同一本谱（copy 1）；选 B 的首选只能服务 1 场，
    # A 让到 ED-A2 后两场都能开，场数优先
    demand_a = Demand("RH-A", "ED-A1", (
        opt("ED-A1", [1, 2], 1.0, preferred=True),
        opt("ED-A2", [3, 4], 0.5),
    ))
    demand_b = Demand("RH-B", "ED-B1", (
        opt("ED-B1", [1, 5], 1.0, preferred=True),
    ))
    served, chosen, summary = plan([demand_a, demand_b])
    assert served == 2
    assert chosen["RH-A"].edition_code == "ED-A2"
    assert chosen["RH-B"].edition_code == "ED-B1"
    assert summary["served_count"] == 2

    report = explain([demand_a, demand_b], chosen)
    concession = report["concessions"][0]
    assert concession["rehearsal_code"] == "RH-A"
    assert concession["yielded_edition"] == "ED-A1"
    assert concession["accepted_edition"] == "ED-A2"
    # 让出来的 copy 1 借给了 RH-B，要能说清谁拿了哪本谱
    beneficiary = next(item for item in concession["copy_beneficiaries"] if item["copy_id"] == 1)
    assert beneficiary == {"copy_id": 1, "lent_to_rehearsal": "RH-B", "used_in_edition": "ED-B1"}
    assert report["unserved"] == []


def test_tie_on_count_prefers_higher_total_then_smaller_max_regret():
    # 两场都能服务、且都要在首选与备选间二选一，互斥只发生在 copy 9 上
    # 方案甲：A 首选(1.0) + B 备选(0.2)；方案乙：A 备选(0.9) + B 首选(1.0)
    # 归一化总分：乙 1.9 > 甲 1.2，乙胜出（最大遗憾也更小）
    demand_a = Demand("RH-A", "ED-A1", (
        opt("ED-A1", [9, 10], 1.0, preferred=True),
        opt("ED-A2", [11, 12], 0.9),
    ))
    demand_b = Demand("RH-B", "ED-B1", (
        opt("ED-B1", [9, 13], 1.0, preferred=True),
        opt("ED-B2", [14, 15], 0.2),
    ))
    served, chosen, summary = plan([demand_a, demand_b])
    assert served == 2
    assert chosen["RH-A"].edition_code == "ED-A2"
    assert chosen["RH-B"].edition_code == "ED-B1"
    assert summary["sum_normalized_score"] == 1.9
    assert summary["max_regret"] == 0.1


def test_max_regret_breaks_sum_tie_deterministically():
    # 两个可行方案都服务 3 场、归一化总分同为 2.6：
    # 甲：A、B 各让 0.2，C 保首选（最大遗憾 0.2）
    # 乙：A、B 保首选，C 让 0.4（最大遗憾 0.4）
    # 最大遗憾更小的甲胜出，证明总分打平时照顾让得最远的那场
    demand_a = Demand("RH-A", "ED-A1", (
        opt("ED-A1", [10, 11], 1.0, preferred=True),
        opt("ED-A2", [12, 13], 0.8),
    ))
    demand_b = Demand("RH-B", "ED-B1", (
        opt("ED-B1", [14, 15], 1.0, preferred=True),
        opt("ED-B2", [16, 17], 0.8),
    ))
    # C 的首选同时撞 A、B 的首选；C 的备选同时撞 A、B 的备选，
    # 迫使全场只能在"两人小让"与"一人远让"之间选
    demand_c = Demand("RH-C", "ED-C1", (
        opt("ED-C1", [11, 15], 1.0, preferred=True),
        opt("ED-C2", [13, 17], 0.6),
    ))
    served, chosen, summary = plan([demand_a, demand_b, demand_c])
    assert served == 3
    assert chosen["RH-A"].edition_code == "ED-A2"
    assert chosen["RH-B"].edition_code == "ED-B2"
    assert chosen["RH-C"].edition_code == "ED-C1"
    assert summary["sum_normalized_score"] == 2.6
    assert summary["max_regret"] == 0.2


def test_options_blocked_by_earlier_lending_are_skipped_and_explained():
    demand = Demand("RH-X", "ED-X1", (
        Option("ED-X1", frozenset([30, 31]), 10.0, 1.0, True,
               blocked=True, blocking_copy_ids=(30, 31)),
        Option("ED-X2", frozenset([32, 33]), 4.0, 0.4, False),
    ))
    served, chosen, _ = plan([demand])
    assert served == 1
    assert chosen["RH-X"].edition_code == "ED-X2"
    report = explain([demand], chosen)
    assert report["concessions"][0]["yielded_edition"] == "ED-X1"

    fully_blocked = Demand("RH-Z", "ED-Z1", (
        Option("ED-Z1", frozenset([40, 41]), 10.0, 1.0, True,
               blocked=True, blocking_copy_ids=(40, 41)),
    ))
    served, chosen, _ = plan([fully_blocked])
    assert served == 0 and chosen == {}
    report = explain([fully_blocked], chosen)
    assert report["unserved"][0]["blocked_by_earlier_lending"][0]["blocking_copy_ids"] == [40, 41]


def test_unserved_demand_lists_every_blocked_option():
    # X 听分明显更低，冲突时由 Y 开练；X 的两个版本都被同一批谱堵住
    demand = Demand("RH-X", "ED-X1", (
        opt("ED-X1", [30, 31], 0.4, preferred=True),
        opt("ED-X2", [32, 33], 0.2),
    ))
    holder = Demand("RH-Y", "ED-Y1", (
        opt("ED-Y1", [30, 31, 32, 33], 1.0, preferred=True),
    ))
    served, chosen, _ = plan([demand, holder])
    assert served == 1
    assert "RH-Y" in chosen
    report = explain([demand, holder], chosen)
    assert report["unserved"][0]["rehearsal_code"] == "RH-X"
    blocked = {item["edition_code"] for item in report["unserved"][0]["blocked_within_batch"]}
    assert blocked == {"ED-X1", "ED-X2"}
