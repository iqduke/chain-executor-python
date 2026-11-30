"""链式执行结果。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Iterable, Optional, Sequence, TypeVar

from .context import ChainContext

T = TypeVar("T")


@dataclass(frozen=True)
class ChainResult(Generic[T]):
    """链式执行结果：成败、错误信息、业务数据、上下文、全链路日志与耗时。

    不可变对象，``logs`` 是元组。
    """

    is_success: bool
    error_message: str
    data: Optional[T]
    context: ChainContext[T]
    logs: Sequence[str]
    elapsed_ms: int

    @classmethod
    def success(cls, data: Optional[T], context: ChainContext[T], logs: Iterable[str],
                elapsed_ms: int) -> "ChainResult[T]":
        return cls(True, "", data, context, tuple(logs), elapsed_ms)

    @classmethod
    def failure(cls, error_message: str, context: ChainContext[T], logs: Iterable[str],
                elapsed_ms: int) -> "ChainResult[T]":
        return cls(False, error_message, None, context, tuple(logs), elapsed_ms)
