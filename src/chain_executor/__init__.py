"""链式业务执行框架（Python 版）。

移植自 .NET 的 ChainExecutor.NetCoreApp v2.0：把初始化、校验、处理、事务
编排成一条可追踪、异常隔离的调用链。暂不提供 asyncio 版本。
"""

from __future__ import annotations

from .context import ChainContext
from .exceptions import CustomValidationException
from .executor import ChainExecutor
from .result import ChainResult

__all__ = ["ChainContext", "ChainExecutor", "ChainResult", "CustomValidationException"]
__version__ = "1.0.0"
