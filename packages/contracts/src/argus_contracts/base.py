"""Lớp nền cho mọi mô hình dữ liệu của ARGUS (hợp đồng sự kiện, API Core).

Pydantic ở chế độ lỏng ép `true/false` thành `1/0` cho trường số, và `0/1`, `"yes"` thành bool — yêu cầu sai lược
đồ (`"yaw_deg": false`, `"enabled": 0`) vẫn được nhận. Kiểm thử hợp đồng Schemathesis phát hiện điều này.
`ApiModel` giữ đúng kiểu JSON cho số và bool, còn lại vẫn ở chế độ lỏng (UUID, ngày giờ nhận từ chuỗi JSON).
"""

from __future__ import annotations

import types
from enum import Enum
from typing import Annotated, Any, ClassVar, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, model_validator


def _is_number(tp: Any) -> bool:
    origin = get_origin(tp)
    if origin is Annotated:
        return _is_number(get_args(tp)[0])
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(tp) if a is not type(None)]
        return bool(args) and all(_is_number(a) for a in args)
    return (
        isinstance(tp, type) and issubclass(tp, (int, float)) and not issubclass(tp, (bool, Enum))
    )


def _is_bool(tp: Any) -> bool:
    origin = get_origin(tp)
    if origin is Annotated:
        return _is_bool(get_args(tp)[0])
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(tp) if a is not type(None)]
        return args == [bool]
    return tp is bool


def _has_nul(v: Any, depth: int = 0) -> bool:
    if isinstance(v, str):
        return "\x00" in v
    if depth > 8:
        return False
    if isinstance(v, dict):
        return any(_has_nul(k, depth + 1) or _has_nul(x, depth + 1) for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return any(_has_nul(x, depth + 1) for x in v)
    return False


def _names(cls: type[BaseModel], pred: Any) -> frozenset[str]:
    out: set[str] = set()
    for name, field in cls.model_fields.items():
        if pred(field.annotation):
            out.add(name)
            if field.alias:
                out.add(field.alias)
    return frozenset(out)


class ApiModel(BaseModel):
    """BaseModel giữ đúng kiểu JSON cho số và bool (một lần kiểm cho cả mô hình, trước khi Pydantic ép kiểu):
    trường số không nhận true/false; trường bool chỉ nhận true/false (không nhận 0/1 hay "yes")."""

    # JSON không có NaN/Infinity (json.loads của Python lại nhận) ⇒ từ chối, tránh tràn số trong hình học/thống kê
    model_config = ConfigDict(allow_inf_nan=False)

    __numeric_fields__: ClassVar[frozenset[str]] = frozenset()
    __bool_fields__: ClassVar[frozenset[str]] = frozenset()

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        cls.__numeric_fields__ = _names(cls, _is_number)
        cls.__bool_fields__ = _names(cls, _is_bool)

    @model_validator(mode="before")
    @classmethod
    def _json_types(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if _has_nul(data):
            raise ValueError("Chuỗi không được chứa ký tự NUL (U+0000)")
        bad = sorted(k for k in cls.__numeric_fields__ if isinstance(data.get(k), bool))
        if bad:
            raise ValueError(f"Trường cần giá trị số, không nhận true/false: {', '.join(bad)}")
        bad = sorted(
            k
            for k in cls.__bool_fields__
            if k in data and data[k] is not None and not isinstance(data[k], bool)
        )
        if bad:
            raise ValueError(f"Trường chỉ nhận true/false: {', '.join(bad)}")
        return data
