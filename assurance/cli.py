"""保险复核命令行：adjudicate（裁决+出查案页）与 query（询问型式区间）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engine import adjudicate, pattern_range
from .evidence import load_case
from .errors import AssuranceError
from .report import write_publication


def _cmd_adjudicate(args: argparse.Namespace) -> int:
    bundle = load_case(args.case_dir)
    verdict = adjudicate(bundle.policy, bundle.booklet)

    payload = {
        "case_id": verdict.case_id,
        "status": verdict.status,
        "signed_off": verdict.signed_off,
        "booklet_id": verdict.booklet_id,
        "days": verdict.days,
        "limit": verdict.limit,
        "feasible": verdict.feasible,
        "feasible_vector_count": verdict.feasible_vector_count,
        "worst_unreadable": verdict.worst_unreadable,
        "best_unreadable": verdict.best_unreadable,
        "reasons": verdict.reasons,
    }
    if args.out:
        page = write_publication(verdict, bundle, args.out)
        payload["publication"] = str(page)
        payload["worst_schedule"] = [
            {
                "day": d.day,
                "down_archives": list(d.down_archives),
                "down_names": list(d.down_names),
                "readable": d.readable,
            }
            for d in verdict.worst_schedule
        ]
    print(json.dumps(payload, ensure_ascii=False, indent=2))

    # 退出码语义：签认 0；超限额/抵触/候补均非 0 并区分
    return {
        "signed": 0,
        "rejected_over_limit": 2,
        "credential_conflict": 3,
        "awaiting_booklet": 4,
    }[verdict.status]


def _cmd_query(args: argparse.Namespace) -> int:
    bundle = load_case(args.case_dir)
    if bundle.booklet is None:
        raise AssuranceError("缺试验册，无法询问")
    target = tuple(sorted(args.down_archives))
    lo, hi = pattern_range(bundle.booklet, bundle.policy, target)
    print(json.dumps(
        {"pattern_down_archives": list(target), "min_days": lo, "max_days": hi},
        ensure_ascii=False,
    ))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="assurance",
        description="离线读盘复本可用性保险复核（只凭合计数，不假设口间独立）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_adj = sub.add_parser("adjudicate", help="裁决一份保约并生成查案页")
    p_adj.add_argument("case_dir", help="查案目录（policy.json/booklet.json/验单）")
    p_adj.add_argument("--out", help="查案页输出目录")
    p_adj.set_defaults(func=_cmd_adjudicate)

    p_q = sub.add_parser("query", help="询问某停摆型式在可行搭配中的天数区间")
    p_q.add_argument("case_dir")
    p_q.add_argument(
        "--down-archives", nargs="+", default=[],
        help="当天恰停的档号；不给表示全开型式",
    )
    p_q.set_defaults(func=_cmd_query)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except AssuranceError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
