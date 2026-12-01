"""保险复核可恢复错误。"""


class AssuranceError(Exception):
    """核算输入或凭据本身有误，向鉴证员明示。"""
