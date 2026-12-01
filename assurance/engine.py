"""只凭合计数还原逐日状态，并精确核算最坏失读天数。

枚举对象不是各口独立的开关，而是 D 天里**完整日状态的联合分布**
（每种“哪些口一起停”的型式各出现几天）。这样联合停摆项天然成立，
也不引入任何口间独立假设——题目明确禁止靠猜独立给答案。

小工况（读口数 N、天数 D）下型式总数为 2^N，计数向量个数为
C(2^N + D - 1, D)，本模块的目标工况（N<=4, D<=6）可精确穷举；
枚举中带边际/联合余量剪枝。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from typing import Optional

from .errors import AssuranceError
from .model import Booklet, CustodyPolicy

# 裁决状态
AWAITING_BOOKLET = "awaiting_booklet"        # 缺本次实启所需的获签整册，候补
CREDENTIAL_CONFLICT = "credential_conflict"  # 所有数合不起来，试验凭据抵触
SIGNED = "signed"                            # 限额守得住，签认
REJECTED_OVER_LIMIT = "rejected_over_limit"  # 最坏失读超过限额，不签


@dataclass
class DayState:
    """一天的完整状态。"""

    day: int
    down_archives: tuple[str, ...]
    down_names: tuple[str, ...]
    readable: bool


@dataclass
class PatternStat:
    """一种停摆型式在所有可行搭配中的发生天数区间。"""

    down_archives: tuple[str, ...]
    min_days: int
    max_days: int


@dataclass
class Verdict:
    status: str
    case_id: str
    policy_id: str
    booklet_id: Optional[str]
    days: int
    limit: int
    worst_unreadable: Optional[int] = None
    best_unreadable: Optional[int] = None
    feasible: bool = False
    feasible_vector_count: int = 0
    worst_schedule: list[DayState] = field(default_factory=list)
    best_schedule: list[DayState] = field(default_factory=list)
    pattern_stats: list[PatternStat] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    archive_to_name: dict[str, str] = field(default_factory=dict)
    # 证据定位（档号/批次绑定），由 evidence 层填摘要
    evidence_refs: dict[str, str] = field(default_factory=dict)

    @property
    def signed_off(self) -> bool:
        return self.status == SIGNED


def _all_states(n: int) -> list[tuple[bool, ...]]:
    """每个元素是长度 n 的停摆布尔向量（True=该口当天停）。"""
    states: list[tuple[bool, ...]] = []
    for bits in range(1 << n):
        states.append(tuple(bool(bits & (1 << i)) for i in range(n)))
    return states


def _state_down_archives(state: tuple[bool, ...], archives: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(arc for arc, down in zip(archives, state) if down)


def _is_unreadable(state: tuple[bool, ...], archives: tuple[str, ...],
                   policy: CustodyPolicy) -> bool:
    down = set(_state_down_archives(state, archives))
    for group in policy.groups:
        available = sum(1 for port in group.fragments.values() if port not in down)
        if available < group.quorum:
            return True
    return False


def feasible_schedules(booklet: Booklet, policy: CustodyPolicy):
    """枚举与试验册全部合计数相符的日状态计数向量。

    返回 ``(archives, states, vectors)``：

    - ``archives``：按位对齐的档号序列；
    - ``states``：长度 2^N 的日状态布尔向量序列；
    - ``vectors``：每个可行解一个 tuple，``vectors[k][s]`` 是型式 ``s``
      在 D 天中出现的天数，sum 为 D。
    """

    mapped = _map_booklet_to_policy(booklet, policy)
    archives: tuple[str, ...] = tuple(policy.archive_ids)
    name_of = mapped
    n = len(archives)
    states = _all_states(n)

    # 边际约束（按档号对齐）
    marginal_remaining = [0] * n
    for i, arc in enumerate(archives):
        name = name_of[arc]
        marginal_remaining[i] = booklet.marginals[name]

    # 联合约束（口名 -> 档号集合 -> 状态位掩码集合）
    joint_remaining: list[int] = []
    joint_state_sets: list[frozenset[int]] = []
    for joint in booklet.joints:
        want = {booklet.archives[p].archive_id for p in joint.ports}
        idxs = {archives.index(arc) for arc in want}
        matching = frozenset(
            s for s, state in enumerate(states)
            if all(state[i] for i in idxs)
        )
        joint_state_sets.append(matching)
        joint_remaining.append(joint.days)

    vectors: list[tuple[int, ...]] = []
    counts = [0] * len(states)

    def can_cover(rem_days: int) -> bool:
        # 每种剩余需求都还能被剩余天数里的合适型式覆盖；
        # 注意同一种日型式可以重复多天，上界是“合适型式数 × 剩余天数”。
        if any(need < 0 or need > rem_days for need in marginal_remaining):
            return False
        if any(need < 0 or need > rem_days for need in joint_remaining):
            return False
        for i, need in enumerate(marginal_remaining):
            if need == 0:
                continue
            suitable = sum(1 for state in states if state[i])
            if suitable == 0 or need > suitable * rem_days:
                return False
        for need, state_set in zip(joint_remaining, joint_state_sets):
            if need and need > len(state_set) * rem_days:
                return False
        return True

    def recurse(s: int, rem_days: int) -> None:
        if not can_cover(rem_days):
            return
        if s == len(states):
            if rem_days == 0 and all(x == 0 for x in marginal_remaining) \
                    and all(x == 0 for x in joint_remaining):
                vectors.append(tuple(counts))
            return
        state = states[s]
        max_take = rem_days
        # 取 t 天型式 s：t 不能超过任何“当天在停”的口的剩余边际
        for i, down in enumerate(state):
            if down:
                max_take = min(max_take, marginal_remaining[i])
        for j, state_set in enumerate(joint_state_sets):
            if s in state_set:
                max_take = min(max_take, joint_remaining[j])
        for t in range(max_take + 1):
            counts[s] = t
            for i, down in enumerate(state):
                if down:
                    marginal_remaining[i] -= t
            for j, state_set in enumerate(joint_state_sets):
                if s in state_set:
                    joint_remaining[j] -= t
            recurse(s + 1, rem_days - t)
            for i, down in enumerate(state):
                if down:
                    marginal_remaining[i] += t
            for j, state_set in enumerate(joint_state_sets):
                if s in state_set:
                    joint_remaining[j] += t
        counts[s] = 0

    recurse(0, booklet.days)
    return archives, states, vectors, name_of


def _map_booklet_to_policy(booklet: Booklet, policy: CustodyPolicy) -> dict[str, str]:
    """档号对齐：返回 档号 -> 册内口名；档号集合必须与保约完全一致。"""

    booklet_archives = {arc.archive_id for arc in booklet.archives.values()}
    policy_archives = policy.archive_set()
    if booklet_archives != policy_archives:
        raise AssuranceError(
            f"试验册 {booklet.booklet_id} 档号 {sorted(booklet_archives)} 与保约 "
            f"{policy.policy_id} 档号 {sorted(policy_archives)} 对不上，禁止拼册核算"
        )
    return booklet.archive_to_name()


def _expand(vector: tuple[int, ...], archives: tuple[str, ...],
            states: list[tuple[bool, ...]], name_of: dict[str, str],
            policy: CustodyPolicy) -> list[DayState]:
    schedule: list[DayState] = []
    day = 1
    for s, repeat in enumerate(vector):
        for _ in range(repeat):
            down_arc = _state_down_archives(states[s], archives)
            schedule.append(DayState(
                day=day,
                down_archives=down_arc,
                down_names=tuple(name_of[a] for a in down_arc),
                readable=not _is_unreadable(states[s], archives, policy),
            ))
            day += 1
    return schedule


def pattern_range(booklet: Booklet, policy: CustodyPolicy,
                  down_archives: tuple[str, ...]) -> tuple[int, int]:
    """询问：某一停摆型式（恰为这些档号当天停）在可行搭配中最少/最多发生几天。"""

    archives, states, vectors, _ = feasible_schedules(booklet, policy)
    if not vectors:
        raise AssuranceError("凭据抵触，无可行逐日搭配，无法询问型式区间")
    target = tuple(sorted(down_archives))
    matches = [
        s for s, state in enumerate(states)
        if tuple(sorted(_state_down_archives(state, archives))) == target
    ]
    if not matches:
        raise AssuranceError(f"档号 {down_archives} 不在保约范围内")
    idx = matches[0]
    counts = [v[idx] for v in vectors]
    return min(counts), max(counts)


def adjudicate(policy: CustodyPolicy, booklet: Optional[Booklet] = None) -> Verdict:
    """按保险复核约定对一份保约+其获签整册作裁决。"""

    base = Verdict(
        status=AWAITING_BOOKLET,
        case_id=policy.case_id,
        policy_id=policy.policy_id,
        booklet_id=booklet.booklet_id if booklet else None,
        days=booklet.days if booklet else 0,
        limit=policy.tolerated_unreadable_days,
    )

    # 1) 缺册 / 未签 / 非本次实启组件的册：候补，不签
    if booklet is None:
        base.reasons.append("缺少本次实启所需的获签整册，须候补后方可复核")
        return base
    if not booklet.signed:
        base.reasons.append(f"试验册 {booklet.booklet_id} 未获签，须候补获签整册")
        return base
    if booklet.component_batch != policy.component_batch:
        base.reasons.append(
            f"试验册绑定组件 {booklet.component_batch}，与本次接班组件 "
            f"{policy.component_batch} 不符，须候补本批次整册"
        )
        return base

    base.days = booklet.days
    base.archive_to_name = booklet.archive_to_name()
    base.evidence_refs["booklet_id"] = booklet.booklet_id
    base.evidence_refs["component_batch"] = booklet.component_batch
    base.evidence_refs["joint_terms"] = (
        "none-recorded" if not booklet.has_joint_terms else "recorded"
    )

    # 2) 档号对齐（不许拼册）；对不上按候补处理
    try:
        archives, states, vectors, name_of = feasible_schedules(booklet, policy)
    except AssuranceError as exc:
        base.reasons.append(str(exc))
        return base

    # 3) 合计数合不起来：试验凭据抵触（含联合天数超过边际等语义抵触）
    if not vectors:
        base.status = CREDENTIAL_CONFLICT
        base.evidence_refs["booklet_id"] = booklet.booklet_id
        base.evidence_refs["component_batch"] = booklet.component_batch
        base.evidence_refs["joint_terms"] = (
            "none-recorded" if not booklet.has_joint_terms else "recorded"
        )
        base.archive_to_name = booklet.archive_to_name()
        base.reasons.append(
            "边际计数与联合项在等权逐日模型下无任何可行搭配，试验凭据抵触"
        )
        return base

    base.feasible = True
    base.feasible_vector_count = len(vectors)

    # 4) 在所有合法逐日搭配中求失读日的最好/最坏值
    scored: list[tuple[int, tuple[int, ...]]] = []
    per_pattern_min: Optional[list[int]] = None
    per_pattern_max: Optional[list[int]] = None
    for vector in vectors:
        unreadable = 0
        for s, repeat in enumerate(vector):
            if repeat and _is_unreadable(states[s], archives, policy):
                unreadable += repeat
        scored.append((unreadable, vector))
        if per_pattern_min is None:
            per_pattern_min = list(vector)
            per_pattern_max = list(vector)
        else:
            for s, c in enumerate(vector):
                per_pattern_min[s] = min(per_pattern_min[s], c)
                per_pattern_max[s] = max(per_pattern_max[s], c)

    worst_unreadable, worst_vector = max(scored, key=lambda item: item[0])
    best_unreadable, best_vector = min(scored, key=lambda item: item[0])
    base.worst_unreadable = worst_unreadable
    base.best_unreadable = best_unreadable
    base.worst_schedule = _expand(worst_vector, archives, states, name_of, policy)
    base.best_schedule = _expand(best_vector, archives, states, name_of, policy)

    for s, state in enumerate(states):
        down = _state_down_archives(state, archives)
        base.pattern_stats.append(PatternStat(
            down_archives=down,
            min_days=per_pattern_min[s],
            max_days=per_pattern_max[s],
        ))

    # 5) 限额判定
    if worst_unreadable <= policy.tolerated_unreadable_days:
        base.status = SIGNED
        base.reasons.append(
            f"最坏失读 {worst_unreadable} 天 <= 限额 {policy.tolerated_unreadable_days} 天，签认"
        )
    else:
        base.status = REJECTED_OVER_LIMIT
        base.reasons.append(
            f"最坏失读 {worst_unreadable} 天 > 限额 {policy.tolerated_unreadable_days} 天，"
            "不签；附导致超额的合法逐日安排（与试验册全部合计数相符）"
        )
    return base


def pairwise_joint_combinations(ports: tuple[str, ...]) -> list[tuple[str, ...]]:
    """供造册/测试使用：列出所有两口及以上的联合项口集。"""

    out: list[tuple[str, ...]] = []
    for r in range(2, len(ports) + 1):
        out.extend(tuple(sorted(c)) for c in combinations(ports, r))
    return out
