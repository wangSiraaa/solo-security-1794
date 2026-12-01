"""试验册与托管保约的数据模型。

设计要点（对应保险复核约定）：

1. 试验册只登记**合计数**：一册覆盖的天数、每个具名读口在这一册里失效的
   天数，以及可选的“若干指定读口曾在多少天一起失效”的联合项；不登记逐日明细。
2. 试验册绑定实际接班组件（``component_batch``），同口不同名一律按试验时的
   档号（``PortArchive``）比对，禁止把不同册拼成一本。
3. 托管保约另持本案的片组摆放（互斥片组：同组片不得落在同一读口）、成功读卷
   所需的每组 quorum，以及整季容许失读天数。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from .errors import AssuranceError


@dataclass(frozen=True)
class PortArchive:
    """一个读口在某次试验里的具名记录。

    ``name`` 是该册试验时使用的口名，``archive_id`` 是档号；跨册/与保约
    比对时只认档号。
    """

    name: str
    archive_id: str


@dataclass(frozen=True)
class JointOutage:
    """联合项：``ports`` 里所有口在同一天一起停，共发生 ``days`` 天。"""

    ports: tuple[str, ...]
    days: int

    def normalized(self) -> "JointOutage":
        return JointOutage(tuple(sorted(self.ports)), self.days)


@dataclass(frozen=True)
class Booklet:
    """供货方有效试验册（只有合计数，没有每日明细）。"""

    booklet_id: str
    component_batch: str
    days: int
    # 口名 -> 该口失效天数（边际计数）
    marginals: Mapping[str, int]
    # 联合停摆合计；空元组列表表示“完整册明确没有采联合项”
    joints: tuple[JointOutage, ...] = field(default_factory=tuple)
    # 口名 -> 档号，处理同口不同名
    archives: Mapping[str, PortArchive] = field(default_factory=dict)
    signed: bool = True
    note: str = ""

    def __post_init__(self) -> None:
        if self.days <= 0:
            raise AssuranceError(f"试验册 {self.booklet_id} 天数必须为正")
        if not self.marginals:
            raise AssuranceError(f"试验册 {self.booklet_id} 至少要登记一个读口")
        for name, down in self.marginals.items():
            if not 0 <= down <= self.days:
                raise AssuranceError(
                    f"试验册 {self.booklet_id} 口 {name} 失效天数 {down} 超出 0..{self.days}"
                )
            if name not in self.archives:
                raise AssuranceError(
                    f"试验册 {self.booklet_id} 口 {name} 缺少档号登记，无法跨册比对"
                )
        seen: set[tuple[str, ...]] = set()
        for joint in self.joints:
            key = tuple(sorted(joint.ports))
            if len(set(key)) != len(key) or len(key) < 2:
                raise AssuranceError(f"试验册 {self.booklet_id} 联合项口集非法: {key}")
            if key in seen:
                raise AssuranceError(f"试验册 {self.booklet_id} 联合项 {key} 重复登记")
            seen.add(key)
            if not 0 <= joint.days <= self.days:
                raise AssuranceError(
                    f"试验册 {self.booklet_id} 联合项 {key} 天数超出册范围"
                )
            missing = [p for p in key if p not in self.marginals]
            if missing:
                raise AssuranceError(
                    f"试验册 {self.booklet_id} 联合项 {key} 含未登记边际的口 {missing}"
                )
            # 注：联合天数超过边际属于“合计数合不起来”的语义抵触，
            # 不在构造期抛错，交由引擎判为 credential_conflict。

    @property
    def has_joint_terms(self) -> bool:
        return len(self.joints) > 0

    def archive_to_name(self) -> dict[str, str]:
        return {arc.archive_id: name for name, arc in self.archives.items()}


@dataclass(frozen=True)
class FragmentGroup:
    """一组互斥片：组内每片放在不同读口，读卷需至少 ``quorum`` 片同时可取回。"""

    group_id: str
    # 片编号 -> 所在读口档号；同组档号必须互异（互斥片组）
    fragments: Mapping[str, str]
    quorum: int

    def __post_init__(self) -> None:
        ports = list(self.fragments.values())
        if len(ports) != len(set(ports)):
            raise AssuranceError(
                f"片组 {self.group_id} 存在同口多片，违反互斥片组约束: {self.fragments}"
            )
        if not 1 <= self.quorum <= len(ports):
            raise AssuranceError(
                f"片组 {self.group_id} quorum {self.quorum} 超出片数 {len(ports)}"
            )


@dataclass(frozen=True)
class CustodyPolicy:
    """托管人手中的本案保约：片组摆放、读卷条件、整季失读限额。"""

    policy_id: str
    case_id: str
    component_batch: str
    # 本案实际分存涉及的读口档号
    archive_ids: tuple[str, ...]
    groups: tuple[FragmentGroup, ...]
    # 整季容许读不全的天数
    tolerated_unreadable_days: int

    def __post_init__(self) -> None:
        if self.tolerated_unreadable_days < 0:
            raise AssuranceError("失读限额不能为负")
        known = set(self.archive_ids)
        for group in self.groups:
            unknown = [p for p in group.fragments.values() if p not in known]
            if unknown:
                raise AssuranceError(
                    f"保约 {self.policy_id} 片组 {group.group_id} 引用了未知档号 {unknown}"
                )

    def archive_set(self) -> set[str]:
        return set(self.archive_ids)
