"""贯穿整条链的执行上下文。"""

from __future__ import annotations

from typing import Any, Dict, Generic, Optional, TypeVar

T = TypeVar("T")


class ChainContext(Generic[T]):
    """链式执行上下文。

    - ``data``：被加工的业务模型
    - ``parameters``：链路入参（整个流程共享）
    - ``items``：跨步骤临时数据
    - ``services``：按需注册的服务，对应 .NET 版的 IServiceProvider
    - ``has_error`` / ``error_message``：当前链路状态

    执行器实例不是线程安全的，一条链在单个线程内串完；``parameters`` 因此用普通 dict。
    """

    def __init__(self) -> None:
        self.data: Optional[T] = None
        self.parameters: Dict[str, Any] = {}
        self.items: Dict[str, Any] = {}
        self.services: Dict[Any, Any] = {}
        self.has_error: bool = False
        self.error_message: str = ""

    def get_service(self, key: Any, default: Any = None) -> Any:
        """按注册时的键（类型或字符串名）取服务，未注册时返回 ``default``。"""
        return self.services.get(key, default)

    def put_service(self, key: Any, service: Any) -> None:
        self.services[key] = service

    def mark_error(self, message: str) -> None:
        self.has_error = True
        self.error_message = message

    def __repr__(self) -> str:  # pragma: no cover - 仅便于调试
        state = f"error={self.error_message!r}" if self.has_error else "ok"
        return f"ChainContext(data={self.data!r}, {state}, items={self.items!r})"
