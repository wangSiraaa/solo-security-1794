"""保险复核侧的只读盘可用性核算（零第三方依赖）。

模块划分：

- :mod:`assurance.model`   试验册、托管保约、裁决结果的数据结构与校验；
- :mod:`assurance.engine`  只凭合计数还原逐日状态，并精确求最坏/最好失读天数；
- :mod:`assurance.evidence` 凭据留痕（档号绑定、摘要、原机试启/读件验单保留）；
- :mod:`assurance.report`  正式查案页（公开 HTML / Markdown）与内柜索引；
- :mod:`assurance.cli`     命令行入口。
"""

from .model import (
    Booklet,
    CustodyPolicy,
    FragmentGroup,
    PortArchive,
)
from .engine import Verdict, adjudicate, feasible_schedules

__all__ = [
    "Booklet",
    "CustodyPolicy",
    "FragmentGroup",
    "PortArchive",
    "Verdict",
    "adjudicate",
    "feasible_schedules",
]
