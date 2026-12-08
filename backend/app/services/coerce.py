"""离线同步过来的日期都是 ISO 字符串，入库前统一转换。"""
from datetime import date, datetime


def to_date(value):
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return value


def to_datetime(value):
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            return None
    return value