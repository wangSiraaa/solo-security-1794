"""凭据留痕：档号绑定、字节摘要、原机试启/读件验单原样保留。

复核结论必须能回溯到具体凭据：

- 试验册绑定接班组件批次，册内每个口带试验时档号；
- 原机试启单（boot receipt）与读件验单（read verification slip）只原样留存，
  不参与改写；
- 公开查案页只引用本案失读依据，其他客户的摆放位置和索赔内容进内柜索引，
  不渲染到公开页面。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .errors import AssuranceError
from .model import (
    Booklet,
    CustodyPolicy,
    FragmentGroup,
    JointOutage,
    PortArchive,
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class CaseBundle:
    """一个查案目录里的全部输入与留痕。"""

    case_dir: Path
    policy: CustodyPolicy
    booklet: Optional[Booklet]
    # 文件名 -> sha256（原始凭据，包含试启单与读件验单）
    source_hashes: dict[str, str]
    # 内柜材料：其他客户摆放/索赔，不进公开页
    internal_only: dict[str, str]


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AssuranceError(f"缺少凭据文件: {path}") from exc
    except json.JSONDecodeError as exc:
        raise AssuranceError(f"凭据文件不是合法 JSON: {path}: {exc}") from exc


def parse_booklet(data: dict) -> Booklet:
    archives = {
        name: PortArchive(name=name, archive_id=arc["archive_id"])
        for name, arc in data["archives"].items()
    }
    joints = tuple(
        JointOutage(ports=tuple(item["ports"]), days=item["days"])
        for item in data.get("joints", [])
    )
    return Booklet(
        booklet_id=data["booklet_id"],
        component_batch=data["component_batch"],
        days=data["days"],
        marginals=dict(data["marginals"]),
        joints=joints,
        archives=archives,
        signed=bool(data.get("signed", True)),
        note=data.get("note", ""),
    )


def parse_policy(data: dict) -> CustodyPolicy:
    groups = tuple(
        FragmentGroup(
            group_id=item["group_id"],
            fragments=dict(item["fragments"]),
            quorum=item["quorum"],
        )
        for item in data["groups"]
    )
    return CustodyPolicy(
        policy_id=data["policy_id"],
        case_id=data["case_id"],
        component_batch=data["component_batch"],
        archive_ids=tuple(data["archive_ids"]),
        groups=groups,
        tolerated_unreadable_days=data["tolerated_unreadable_days"],
    )


def load_case(case_dir: str | Path) -> CaseBundle:
    case_dir = Path(case_dir)
    policy = parse_policy(_load_json(case_dir / "policy.json"))

    booklet_path = case_dir / "booklet.json"
    booklet: Optional[Booklet] = None
    if booklet_path.exists():
        booklet = parse_booklet(_load_json(booklet_path))

    source_hashes: dict[str, str] = {}
    for item in sorted(case_dir.iterdir()):
        if item.is_file():
            source_hashes[item.name] = sha256_file(item)

    internal_only: dict[str, str] = {}
    internal_path = case_dir / "internal_cabinet.json"
    if internal_path.exists():
        raw = _load_json(internal_path)
        for entry in raw.get("other_clients", []):
            internal_only[entry["client_id"]] = sha256_bytes(
                json.dumps(entry, ensure_ascii=False, sort_keys=True).encode("utf-8")
            )

    return CaseBundle(
        case_dir=case_dir,
        policy=policy,
        booklet=booklet,
        source_hashes=source_hashes,
        internal_only=internal_only,
    )


def evidence_manifest(bundle: CaseBundle) -> dict:
    """生成可随公开查案页归档的证据清单（含原机试启/读件验单摘要）。

    其他客户的客户号、摆放位置、索赔内容一律不进公开清单，只保留条目数与
    一份聚合摘要；明细由内柜单独保存。
    """

    internal_aggregate = sha256_bytes(
        json.dumps(
            bundle.internal_only, ensure_ascii=False, sort_keys=True
        ).encode("utf-8")
    )
    manifest = {
        "case_id": bundle.policy.case_id,
        "policy_id": bundle.policy.policy_id,
        "component_batch": bundle.policy.component_batch,
        "source_hashes": bundle.source_hashes,
        "retained_original_slips": sorted(
            name for name in bundle.source_hashes
            if name.startswith(("boot_receipt", "read_slip"))
        ),
        "internal_cabinet_entry_count": len(bundle.internal_only),
        "internal_cabinet_aggregate_sha256": internal_aggregate,
        "internal_cabinet_note": "其他客户摆放位置与索赔内容仅留内柜，公开页不含其标识与明细",
    }
    if bundle.booklet is not None:
        manifest["booklet"] = {
            "booklet_id": bundle.booklet.booklet_id,
            "component_batch": bundle.booklet.component_batch,
            "days": bundle.booklet.days,
            "signed": bundle.booklet.signed,
            "joint_terms": "none-recorded"
            if not bundle.booklet.has_joint_terms else "recorded",
            "archive_binding": {
                name: arc.archive_id
                for name, arc in bundle.booklet.archives.items()
            },
        }
    return manifest
