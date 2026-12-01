"""正式查案页渲染：公开 HTML 与 Markdown，内柜信息单独留索引。"""

from __future__ import annotations

import html
import json
from pathlib import Path

from .engine import (
    AWAITING_BOOKLET,
    CREDENTIAL_CONFLICT,
    REJECTED_OVER_LIMIT,
    SIGNED,
    Verdict,
)
from .evidence import CaseBundle, evidence_manifest, sha256_bytes

_STATUS_CN = {
    SIGNED: "签认（限额守得住）",
    REJECTED_OVER_LIMIT: "不予签认（最坏失读超限额）",
    CREDENTIAL_CONFLICT: "试验凭据抵触（合计数合不起来）",
    AWAITING_BOOKLET: "候补（缺本次实启获签整册）",
}


def _schedule_rows(verdict: Verdict, schedule) -> str:
    rows = []
    for day in schedule:
        ports = "、".join(day.down_archives) if day.down_archives else "全开（无停口）"
        mark = "失读" if not day.readable else "可读"
        rows.append(
            f"<tr><td>第 {day.day} 天</td><td>{html.escape(ports)}</td>"
            f"<td class='{mark}'>{mark}</td></tr>"
        )
    return "\n".join(rows)


def render_public_html(verdict: Verdict, bundle: CaseBundle) -> str:
    """公开查案页：只含本案失读依据，绝不渲染其他客户摆放/索赔。"""

    manifest = evidence_manifest(bundle)
    status_cn = _STATUS_CN[verdict.status]
    booklet = bundle.booklet

    joint_line = "—"
    marginal_line = "—"
    if booklet is not None:
        marginal_line = "；".join(
            f"{html.escape(name)}（档号 {html.escape(booklet.archives[name].archive_id)}）"
            f"停 {down} 天"
            for name, down in booklet.marginals.items()
        )
        if booklet.has_joint_terms:
            joint_line = "；".join(
                f"{'、'.join(j.ports)} 同停 {j.days} 天" for j in booklet.joints
            )
        else:
            joint_line = "完整册明确未采联合项（允许凡符合现有数的搭配）"

    facts = f"""
    <section>
      <h2>一、凭据来源</h2>
      <ul>
        <li>案号：{html.escape(verdict.case_id)}；保约号：{html.escape(verdict.policy_id)}</li>
        <li>接班组件批次：{html.escape(bundle.policy.component_batch)}</li>
        <li>试验册：{html.escape(verdict.booklet_id or '（缺册）')}；
            联合项：{html.escape(joint_line) if booklet else '—'}</li>
        <li>边际合计：{marginal_line}</li>
        <li>核算口径：日子等权，每天一套完整开/停状态；按试验时档号比对，不拼册；
            不假设各口独立，直接枚举完整日状态的联合分布。</li>
        <li>原始凭据摘要（含原机试启单、读件验单）见文末证据清单，原件原样保留。</li>
      </ul>
    </section>
    """

    if verdict.feasible:
        result = f"""
    <section>
      <h2>二、最坏天数</h2>
      <ul>
        <li>试验册天数：{verdict.days} 天；与全部合计数相符的逐日搭配数：
            {verdict.feasible_vector_count} 种</li>
        <li><strong>最坏失读：{verdict.worst_unreadable} 天</strong>；
            最好失读：{verdict.best_unreadable} 天</li>
        <li>整季容许失读限额：{verdict.limit} 天</li>
      </ul>
      <h3>各停摆型式的发生天数区间（可询问的合计约束）</h3>
      <table border="1" cellspacing="0" cellpadding="4">
        <tr><th>当天停摆档号</th><th>最少几天</th><th>最多几天</th></tr>
        {''.join(
            f"<tr><td>{html.escape('、'.join(p.down_archives) or '全开')}</td>"
            f"<td>{p.min_days}</td><td>{p.max_days}</td></tr>"
            for p in verdict.pattern_stats
        )}
      </table>
    </section>
    """
        if verdict.status == REJECTED_OVER_LIMIT:
            result += f"""
    <section>
      <h2>三、导致超额的合法逐日安排（交给投保人）</h2>
      <p>下列安排与试验册全部边际/联合合计完全相符，且产生 {verdict.worst_unreadable}
         个失读日，超过限额 {verdict.limit} 天：</p>
      <table border="1" cellspacing="0" cellpadding="4">
        <tr><th>日子</th><th>当天停摆档号</th><th>读卷结果</th></tr>
        {_schedule_rows(verdict, verdict.worst_schedule)}
      </table>
    </section>
    """
        else:
            result += """
    <section><h2>三、签认</h2><p>所有合法逐日搭配的失读天数均不超过限额。</p></section>
    """
    else:
        result = """
    <section>
      <h2>二、核算结论</h2>
      <p>不存在任何与合计数相符的等权逐日搭配，或缺少有效整册；见下方理由。</p>
    </section>
    """

    reasons = "".join(f"<li>{html.escape(r)}</li>" for r in verdict.reasons)
    manifest_json = html.escape(json.dumps(manifest, ensure_ascii=False, indent=2))

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>查案页 {html.escape(verdict.case_id)}</title>
<style>
body {{ font-family: "Noto Sans CJK SC", "Source Han Sans SC", sans-serif;
       margin: 2rem; color: #1a1a1a; }}
h1 {{ border-bottom: 2px solid #444; padding-bottom: .3rem; }}
.verdict {{ font-size: 1.2rem; padding: .8rem 1rem; border-radius: 6px; }}
.signed {{ background: #e2f4e2; border: 1px solid #2e7d32; }}
.rejected, .conflict, .awaiting {{ background: #fdecea; border: 1px solid #c62828; }}
.失读 {{ color: #c62828; font-weight: bold; }}
.可读 {{ color: #2e7d32; }}
table {{ border-collapse: collapse; margin: .5rem 0 1rem; }}
pre {{ background: #f5f5f5; padding: 1rem; overflow-x: auto; font-size: .85rem; }}
.public-note {{ font-size: .9rem; color: #555; }}
</style>
</head>
<body>
<h1>离线读盘复本可用性 · 正式查案页</h1>
<p class="verdict {verdict.status}">结论：{html.escape(status_cn)}</p>
{facts}
{result}
<section>
  <h2>四、裁决理由</h2>
  <ul>{reasons}</ul>
</section>
<section>
  <h2>五、证据清单（原件保留）</h2>
  <pre>{manifest_json}</pre>
  <p class="public-note">其他客户的片组摆放位置与索赔内容仅存内柜，
     本公开页不含其标识与明细；内柜条目数：{manifest["internal_cabinet_entry_count"]}，
     聚合摘要：{manifest["internal_cabinet_aggregate_sha256"][:16]}…。</p>
</section>
</body>
</html>
"""


def render_markdown(verdict: Verdict, bundle: CaseBundle) -> str:
    lines = [
        f"# 查案页 {verdict.case_id}",
        "",
        f"- 结论：**{_STATUS_CN[verdict.status]}**",
        f"- 保约号：{verdict.policy_id}；组件批次：{bundle.policy.component_batch}",
        f"- 试验册：{verdict.booklet_id or '（缺册）'}；限额：{verdict.limit} 天",
        "",
    ]
    if verdict.feasible:
        lines += [
            f"- 可行逐日搭配数：{verdict.feasible_vector_count}",
            f"- **最坏失读：{verdict.worst_unreadable} 天**；最好失读：{verdict.best_unreadable} 天",
            "",
            "## 停摆型式区间",
            "",
            "| 当天停摆档号 | 最少 | 最多 |",
            "|---|---|---|",
        ]
        lines += [
            f"| {'、'.join(p.down_archives) or '全开'} | {p.min_days} | {p.max_days} |"
            for p in verdict.pattern_stats
        ]
        if verdict.status == REJECTED_OVER_LIMIT:
            lines += ["", "## 导致超额的合法逐日安排", ""]
            for day in verdict.worst_schedule:
                ports = "、".join(day.down_archives) or "全开"
                lines.append(
                    f"- 第 {day.day} 天：{ports} —— {'失读' if not day.readable else '可读'}"
                )
    lines += ["", "## 裁决理由", ""]
    lines += [f"- {r}" for r in verdict.reasons]
    return "\n".join(lines) + "\n"


def write_publication(verdict: Verdict, bundle: CaseBundle, out_dir: str | Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    page = out_dir / f"case-{verdict.case_id}.html"
    page.write_text(render_public_html(verdict, bundle), encoding="utf-8")
    md = out_dir / f"case-{verdict.case_id}.md"
    md.write_text(render_markdown(verdict, bundle), encoding="utf-8")
    manifest = out_dir / f"case-{verdict.case_id}.evidence.json"
    manifest.write_text(
        json.dumps(evidence_manifest(bundle), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    # 内柜索引单独存放，不与公开页同文件；只存客户号 -> 明细摘要，
    # 摆放/索赔原文仍只留在查案目录的 internal_cabinet.json 内。
    cabinet = out_dir / f"case-{verdict.case_id}.internal-cabinet.json"
    cabinet.write_text(
        json.dumps(
            {
                "case_id": verdict.case_id,
                "internal_only": bundle.internal_only,
                "aggregate_sha256": sha256_bytes(
                    json.dumps(
                        bundle.internal_only, ensure_ascii=False, sort_keys=True
                    ).encode("utf-8")
                ),
                "handling": "限内柜调阅，禁止并入公开查案页",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return page
