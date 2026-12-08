"""统一序列化：日期转 ISO 字符串，JSON 字段原样返回，前端可直接进 IndexedDB。"""
from datetime import date, datetime


def _v(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def row_to_dict(obj) -> dict:
    return {c.name: _v(getattr(obj, c.name)) for c in obj.__table__.columns}


def rows_to_list(objs) -> list[dict]:
    return [row_to_dict(o) for o in objs]