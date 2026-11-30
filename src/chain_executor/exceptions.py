"""链式业务执行框架的受控异常。"""

from __future__ import annotations

from typing import Optional


class CustomValidationException(Exception):
    """数据验证失败时抛出的受控异常。

    执行器会捕获它并转成失败结果（保留原始 message），不会向外传播。
    业务代码在 :meth:`ChainExecutor.process` / :meth:`ChainExecutor.use_transaction`
    内部主动中断链路时，推荐抛出本异常。
    """

    def __init__(self, message: str, cause: Optional[BaseException] = None) -> None:
        super().__init__(message)
        self.cause = cause
