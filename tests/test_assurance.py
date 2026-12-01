"""保险复核引擎测试：题目原工况、合成保约、边界与独立暴力交叉校验。"""

from __future__ import annotations

import unittest
from itertools import product

from assurance.engine import (
    AWAITING_BOOKLET,
    CREDENTIAL_CONFLICT,
    REJECTED_OVER_LIMIT,
    SIGNED,
    adjudicate,
    feasible_schedules,
    pattern_range,
)
from assurance.evidence import load_case
from assurance.model import (
    Booklet,
    CustodyPolicy,
    FragmentGroup,
    JointOutage,
    PortArchive,
)

ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
CASES = ROOT / "cases"


def make_booklet(ports=("a", "b", "c"), days=4, marginals=None, joints=(),
                 batch="b1", signed=True):
    marginals = marginals or {p: 2 for p in ports}
    archives = {p: PortArchive(p, f"ARC-{p.upper()}") for p in ports}
    return Booklet(
        booklet_id="BK-T",
        component_batch=batch,
        days=days,
        marginals=marginals,
        joints=tuple(JointOutage(tuple(j[0]), j[1]) for j in joints),
        archives=archives,
        signed=signed,
    )


def quorum2_policy(limit=2, batch="b1", ports=("a", "b", "c")):
    archives = tuple(f"ARC-{p.upper()}" for p in ports)
    return CustodyPolicy(
        policy_id="POL-T",
        case_id="case-T",
        component_batch=batch,
        archive_ids=archives,
        groups=(FragmentGroup(
            "g", {f"f{i}": arc for i, arc in enumerate(archives)}, quorum=2
        ),),
        tolerated_unreadable_days=limit,
    )


def brute_force_sequences(booklet: Booklet, policy: CustodyPolicy):
    """独立参考实现：直接枚举 D 天 × N 口的全部逐日开/停序列。"""

    archives, _, _, name_of = feasible_schedules(booklet, policy)
    n = len(archives)
    valid = []
    for seq in product((False, True), repeat=booklet.days * n):
        days = [seq[i * n:(i + 1) * n] for i in range(booklet.days)]
        ok = True
        for i, arc in enumerate(archives):
            if sum(day[i] for day in days) != booklet.marginals[name_of[arc]]:
                ok = False
                break
        if not ok:
            continue
        for joint in booklet.joints:
            want = {booklet.archives[p].archive_id for p in joint.ports}
            idxs = {archives.index(a) for a in want}
            together = sum(all(day[i] for i in idxs) for day in days)
            if together != joint.days:
                ok = False
                break
        if ok:
            valid.append(days)
    return valid, archives


class AlphaBetaOriginalTests(unittest.TestCase):
    def test_alpha_jointed_worst_two_signed_at_limit_two(self):
        # 题设首份试验：a、b 同停两天，最坏失读两天，限额二可签
        booklet = make_booklet(joints=[(("a", "b"), 2)])
        verdict = adjudicate(quorum2_policy(limit=2), booklet)
        self.assertEqual(verdict.status, SIGNED)
        self.assertEqual(verdict.worst_unreadable, 2)
        self.assertEqual(verdict.best_unreadable, 2)

    def test_beta_nojoint_worst_three_rejected_at_limit_one(self):
        # 题设回退组件：无联合项，ab/ac/bc 停 + 全开 -> 失读三天，限额一不签
        booklet = make_booklet(joints=())
        verdict = adjudicate(quorum2_policy(limit=1), booklet)
        self.assertEqual(verdict.status, REJECTED_OVER_LIMIT)
        self.assertEqual(verdict.worst_unreadable, 3)
        # 最好值为 1：6 个停摆人次分 4 天，至少一天有两口同停（鸽巢）
        self.assertEqual(verdict.best_unreadable, 1)
        # 超额证据必须是一条真实合法逐日安排
        self.assertEqual(sum(1 for d in verdict.worst_schedule if not d.readable), 3)
        down_sets = [tuple(sorted(d.down_names)) for d in verdict.worst_schedule]
        self.assertEqual(sorted(down_sets), sorted([
            ("a", "b"), ("a", "c"), ("b", "c"), ()
        ]))

    def test_beta_limit_two_also_fails(self):
        booklet = make_booklet(joints=())
        verdict = adjudicate(quorum2_policy(limit=2), booklet)
        self.assertEqual(verdict.status, REJECTED_OVER_LIMIT)
        self.assertEqual(verdict.worst_unreadable, 3)

    def test_jointed_booklet_cannot_be_merged_with_nojoint(self):
        # 同口不同名/不同册档号对不上 -> 候补，不许拼册
        policy = quorum2_policy()
        booklet = make_booklet(ports=("a", "b", "d"))  # 档号 ARC-D != ARC-C
        verdict = adjudicate(policy, booklet)
        self.assertEqual(verdict.status, AWAITING_BOOKLET)
        self.assertIn("档号", verdict.reasons[0])


class SyntheticPolicyTests(unittest.TestCase):
    def _policy(self, limit=3):
        return CustodyPolicy(
            policy_id="POL-S", case_id="case-S", component_batch="bS",
            archive_ids=("ARC-P1", "ARC-P2", "ARC-P3", "ARC-P4"),
            groups=(
                FragmentGroup("X", {"x1": "ARC-P1", "x2": "ARC-P2"}, 1),
                FragmentGroup("Y", {"y1": "ARC-P3", "y2": "ARC-P4"}, 1),
            ),
            tolerated_unreadable_days=limit,
        )

    def _booklet(self, joints=()):
        return Booklet(
            booklet_id="BK-S", component_batch="bS", days=5,
            marginals={f"p{i}": 2 for i in range(1, 5)},
            joints=tuple(JointOutage(tuple(j[0]), j[1]) for j in joints),
            archives={f"p{i}": PortArchive(f"p{i}", f"ARC-P{i}") for i in range(1, 5)},
        )

    def test_nojoint_worst_four_rejected_limit_three(self):
        verdict = adjudicate(self._policy(3), self._booklet())
        self.assertEqual(verdict.status, REJECTED_OVER_LIMIT)
        self.assertEqual(verdict.worst_unreadable, 4)
        self.assertEqual(verdict.best_unreadable, 0)

    def test_nojoint_explicit_worst_schedule(self):
        verdict = adjudicate(self._policy(3), self._booklet())
        # 最坏安排（不计日子先后）：p1p2×2、p3p4×2、全开 -> 4 个失读日
        down_sets = sorted(
            tuple(sorted(d.down_names)) for d in verdict.worst_schedule
        )
        self.assertEqual(down_sets, sorted([
            ("p1", "p2"), ("p1", "p2"), ("p3", "p4"), ("p3", "p4"), ()
        ]))
        self.assertEqual(
            sum(1 for d in verdict.worst_schedule if not d.readable), 4
        )

    def test_jointed_cross_group_pairs_worst_zero_signed(self):
        joints = [
            (("p1", "p2"), 0), (("p3", "p4"), 0),
            (("p1", "p3"), 1), (("p1", "p4"), 1),
            (("p2", "p3"), 1), (("p2", "p4"), 1),
        ]
        verdict = adjudicate(self._policy(3), self._booklet(joints))
        self.assertEqual(verdict.status, SIGNED)
        self.assertEqual(verdict.worst_unreadable, 0)


class BoundaryTests(unittest.TestCase):
    def test_conflict_booklet_flagged(self):
        booklet = make_booklet(
            marginals={"a": 1, "b": 2, "c": 2},
            joints=[(("a", "b"), 2)],
        )
        verdict = adjudicate(quorum2_policy(), booklet)
        self.assertEqual(verdict.status, CREDENTIAL_CONFLICT)

    def test_missing_booklet_awaits(self):
        verdict = adjudicate(quorum2_policy(), None)
        self.assertEqual(verdict.status, AWAITING_BOOKLET)

    def test_unsigned_booklet_awaits(self):
        verdict = adjudicate(quorum2_policy(), make_booklet(signed=False))
        self.assertEqual(verdict.status, AWAITING_BOOKLET)

    def test_batch_mismatch_awaits(self):
        verdict = adjudicate(quorum2_policy(batch="other"), make_booklet(batch="b1"))
        self.assertEqual(verdict.status, AWAITING_BOOKLET)

    def test_mutual_exclusion_enforced_in_model(self):
        with self.assertRaises(Exception):
            FragmentGroup("bad", {"f1": "ARC-A", "f2": "ARC-A"}, 1)


class PatternQueryAndCrossCheckTests(unittest.TestCase):
    def test_pattern_range_beta(self):
        booklet = make_booklet()
        policy = quorum2_policy()
        # ab 同停型式：最好搭配里 0 天；AB、AB、C、C 合法，最多 2 天
        lo, hi = pattern_range(booklet, policy, ("ARC-A", "ARC-B"))
        self.assertEqual((lo, hi), (0, 2))
        # 全开型式：ABC、ABC、全开、全开合法 -> 最多 2 天；最少 0 天
        lo, hi = pattern_range(booklet, policy, ())
        self.assertEqual((lo, hi), (0, 2))

    def test_engine_matches_brute_force(self):
        cases = [
            (make_booklet(), quorum2_policy()),
            (make_booklet(joints=[(("a", "b"), 2)]), quorum2_policy()),
        ]
        for booklet, policy in cases:
            _, _, vectors, _ = feasible_schedules(booklet, policy)
            sequences, archives = brute_force_sequences(booklet, policy)
            # 计数向量数 <= 序列数；每个向量展开后必须在暴力合法序列集合内
            self.assertLessEqual(len(vectors), len(sequences))
            seq_keys = {
                tuple(tuple(sorted(
                    archives[i] for i, down in enumerate(day) if down
                )) for day in seq)
                for seq in sequences
            }
            for vector in vectors:
                expanded = []
                _, states, _, name_of = feasible_schedules(booklet, policy)
                for s, repeat in enumerate(vector):
                    down = tuple(sorted(
                        archives[i] for i, d in enumerate(states[s]) if d
                    ))
                    expanded.extend([down] * repeat)
                self.assertIn(tuple(expanded), seq_keys)

    def test_case_files_load_and_adjudicate(self):
        expected = {
            "case-alpha-jointed": SIGNED,
            "case-beta-nojoint": REJECTED_OVER_LIMIT,
            "case-syn05-nojoint": REJECTED_OVER_LIMIT,
            "case-syn05-jointed": SIGNED,
            "case-conflict": CREDENTIAL_CONFLICT,
            "case-missing": AWAITING_BOOKLET,
        }
        for name, status in expected.items():
            bundle = load_case(CASES / name)
            verdict = adjudicate(bundle.policy, bundle.booklet)
            self.assertEqual(verdict.status, status, name)

    def test_public_page_never_contains_other_clients(self):
        import tempfile
        from pathlib import Path
        from assurance.report import write_publication, render_public_html

        bundle = load_case(CASES / "case-syn05-nojoint")
        verdict = adjudicate(bundle.policy, bundle.booklet)
        html_text = render_public_html(verdict, bundle)
        self.assertNotIn("CLIENT-INTERNAL-77", html_text)
        self.assertNotIn("内部资料", html_text)
        self.assertNotIn("内部索赔内容", html_text)

        with tempfile.TemporaryDirectory() as tmp:
            write_publication(verdict, bundle, tmp)
            public_files = ["case-case-syn05-nojoint.html",
                            "case-case-syn05-nojoint.md",
                            "case-case-syn05-nojoint.evidence.json"]
            for name in public_files:
                content = Path(tmp, name).read_text(encoding="utf-8")
                self.assertNotIn("CLIENT-INTERNAL-77", content, name)
            cabinet = Path(tmp, "case-case-syn05-nojoint.internal-cabinet.json")
            self.assertIn("CLIENT-INTERNAL-77", cabinet.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
