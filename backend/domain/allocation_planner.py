"""同晚配谱的纯函数规划器。

裁决顺序：
1. 先让尽量多的场次开练（可行方案服务场数最大）。
2. 场数相同时，把每场加权 Borda 按本场最高分折到 [0,1] 同一尺度：
   先比各场归一化听分总和（顾各场总分），再比离首选差距的最大值（顾让得最远的那场）。
3. 仍并列时用确定性签名，保证任意机器上结果一致、可复算。
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Option:
    """一场可凑齐的一个版本方案，及其需要占用的物理分谱册 id。"""
    edition_code: str
    copy_ids: frozenset[int]
    # 该版本在本场加权 Borda 中的原始听分与归一化听分
    score: float
    normalized: float
    is_preferred: bool
    # 该套谱中有分谱册已被当晚更早的批次借出，方案不可再选
    blocked: bool = False
    blocking_copy_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class Demand:
    rehearsal_code: str
    preferred_edition: str
    options: tuple[Option, ...]
    # 归一化首选听分恒为 1.0，遗憾 = 1 - 归一化中选听分


def _option_key(option: Option) -> tuple:
    return (option.edition_code, tuple(sorted(option.copy_ids)))


def plan(demands: list[Demand]):
    """返回 (服务场数, 选中方案字典, 决策指标)。

    选中方案字典形如 {rehearsal_code: Option}；服务场数为 0 时字典为空。
    问题本质是集合打包（NP 难），用贪心可行解做初始界、全员可服务即提前终止，
    配合分支定界把搜索控制在排练组数量级（请求上限 20 场）。
    """
    ordered = sorted(demands, key=lambda d: d.rehearsal_code)

    # 贪心种子：按编码逐场取归一化听分最高且当前可行的方案，先拿到一个较强的下界
    seed: dict[str, Option] = {}
    used: frozenset[int] = frozenset()
    for demand in ordered:
        for option in sorted(demand.options, key=lambda o: (-o.normalized, _option_key(o))):
            if not option.blocked and option.copy_ids.isdisjoint(used):
                seed[demand.rehearsal_code] = option
                used = used | option.copy_ids
                break
    best: dict[str, Option] | None = seed
    # 各场归一化听分上界之和（每场首选恒为 1.0）；总分达到它且全员可服务才无需再找
    score_ceiling = float(len(ordered))

    def metrics(chosen: dict[str, Option]) -> tuple:
        sum_normalized = round(sum(opt.normalized for opt in chosen.values()), 12)
        # 遗憾越大表示离自己首选越远；取最大遗憾做次级裁决
        max_regret = round(max((1.0 - opt.normalized for opt in chosen.values()), default=0.0), 12)
        return (-len(chosen), -sum_normalized, max_regret)

    def signature(chosen: dict[str, Option]) -> tuple:
        return tuple(
            (code, chosen[code].edition_code, tuple(sorted(chosen[code].copy_ids)))
            for code in sorted(chosen)
        )

    def better(chosen: dict[str, Option]) -> bool:
        nonlocal best
        if best is None:
            return True
        current_metrics, candidate_metrics = metrics(best), metrics(chosen)
        if candidate_metrics != current_metrics:
            return candidate_metrics < current_metrics
        return signature(chosen) < signature(best)

    def dfs(index: int, used: frozenset[int], chosen: dict[str, Option]) -> bool:
        """返回 True 表示已找到指标上界方案，可提前终止整棵搜索。"""
        nonlocal best
        remaining = len(ordered) - index
        if best is not None and len(chosen) + remaining < len(best):
            return False  # 剩下的场次全选也追不上当前最优，剪枝
        if index == len(ordered):
            if better(chosen):
                best = dict(chosen)
            # 全员服务且归一化总分触及上界：场数、总分都已最优
            return len(best) == len(ordered) and metrics(best)[1] == -score_ceiling
        demand = ordered[index]
        # 先跳过这场（跳过方案排在前面，配合场数优先的剪枝）
        if dfs(index + 1, used, chosen):
            return True
        for option in sorted(demand.options, key=_option_key):
            if option.blocked or not option.copy_ids.isdisjoint(used):
                continue
            chosen[demand.rehearsal_code] = option
            if dfs(index + 1, used | option.copy_ids, chosen):
                return True
            del chosen[demand.rehearsal_code]
        return False

    dfs(0, frozenset(), {})
    chosen = best or {}
    served = len(chosen)
    summary = {
        "served_count": served,
        "requested_count": len(ordered),
        "sum_normalized_score": round(sum(opt.normalized for opt in chosen.values()), 12),
        "max_regret": round(max((1.0 - opt.normalized for opt in chosen.values()), default=0.0), 12),
    }
    return served, chosen, summary


def explain(demands: list[Demand], chosen: dict[str, Option]):
    """把规划结果展开成可核对的服务明细、让位说明和未服务原因。"""
    by_code = {demand.rehearsal_code: demand for demand in demands}
    served, concessions, unserved = [], [], []
    for code in sorted(by_code):
        demand = by_code[code]
        option = chosen.get(code)
        if option is None:
            blocked_options, conflict_options = [], []
            for candidate in sorted(demand.options, key=_option_key):
                entry = {
                    "edition_code": candidate.edition_code,
                    "copy_ids": sorted(candidate.copy_ids),
                    "normalized_score": candidate.normalized,
                }
                if candidate.blocked:
                    blocked_options.append({
                        **entry,
                        "reason": "one or more copies are already lent to an earlier batch this night",
                        "blocking_copy_ids": list(candidate.blocking_copy_ids),
                    })
                else:
                    conflict_options.append(entry)
            unserved.append({"rehearsal_code": code,
                             "preferred_edition": demand.preferred_edition,
                             "reason": "no complete edition can be assembled for this rehearsal tonight",
                             "blocked_by_earlier_lending": blocked_options,
                             "blocked_within_batch": conflict_options})
            continue
        entry = {
            "rehearsal_code": code,
            "edition_code": option.edition_code,
            "preferred_edition": demand.preferred_edition,
            "is_preferred": option.is_preferred,
            "copy_ids": sorted(option.copy_ids),
            "normalized_score": option.normalized,
            "regret": round(1.0 - option.normalized, 12),
        }
        served.append(entry)
        if not option.is_preferred:
            preferred = next(opt for opt in demand.options if opt.is_preferred)
            beneficiaries = []
            for copy_id in sorted(preferred.copy_ids):
                holder = next(
                    ((other_code, other_opt) for other_code, other_opt in chosen.items()
                     if other_code != code and copy_id in other_opt.copy_ids),
                    None,
                )
                beneficiaries.append({
                    "copy_id": copy_id,
                    "lent_to_rehearsal": holder[0] if holder else None,
                    "used_in_edition": holder[1].edition_code if holder else None,
                })
            concessions.append({
                "rehearsal_code": code,
                "yielded_edition": demand.preferred_edition,
                "accepted_edition": option.edition_code,
                "yielded_copy_ids": sorted(preferred.copy_ids),
                "accepted_copy_ids": sorted(option.copy_ids),
                "copy_beneficiaries": beneficiaries,
                "normalized_score": option.normalized,
                "regret": round(1.0 - option.normalized, 12),
            })
    return {"served": served, "concessions": concessions, "unserved": unserved}
