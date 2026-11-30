"""链式业务执行器。"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from typing import Any, Callable, Generic, Mapping, Optional, TypeVar

from . import _annotations
from .context import ChainContext
from .exceptions import CustomValidationException
from .result import ChainResult

T = TypeVar("T")

_PACKAGE = __name__.rsplit(".", 1)[0]
_FRAME_SKIP_PREFIXES = (_PACKAGE, "typing", "abc")


def _capture_caller() -> str:
    """构造时捕获业务调用方的 ``模块.函数名``，用于日志定位。

    需要向上跳帧而不是固定深度：``ChainExecutor[T]()`` 会先经过
    ``typing._GenericAlias.__call__``，子类和工厂封装同样会插入额外帧。
    """
    frame = sys._getframe(1)
    while frame is not None:
        module = frame.f_globals.get("__name__", "")
        if not module.startswith(_FRAME_SKIP_PREFIXES):
            return f"{module}.{frame.f_code.co_name}"
        frame = frame.f_back
    return "unknown_caller"


def _detail(ex: BaseException) -> str:
    """部分异常（如 KeyError）没有可读 message，退回类型名。"""
    return str(ex) or type(ex).__name__


class ChainExecutor(Generic[T]):
    """链式业务执行器：把初始化、校验、处理、事务编排成一条声明式调用链。

    任一步骤失败后只记录错误并中断后续步骤，异常不会向外传播；最终由
    :meth:`execute` 汇总成 :class:`ChainResult`（含耗时与全链路日志）。

    ::

        result = (ChainExecutor()
                  .init_data(UserCreateModel(id=1, username="张三", age=17))
                  .validate(lambda m: m.username.strip(), "用户名不能为空")
                  .process(lambda ctx: ctx.items.setdefault("step", "格式化完成"))
                  .use_transaction(lambda ctx: repo.save(ctx.data))
                  .on_error(lambda ctx, ex: logging.warning("失败: %s", ex))
                  .execute())

    实例非线程安全，一条链一个实例，用完即弃。
    """

    def __init__(self) -> None:
        self._ctx: ChainContext[T] = ChainContext()
        self._logs: list = []
        self._start = time.perf_counter()
        self._caller = _capture_caller()
        self._before: Optional[Callable[[ChainContext[T]], Any]] = None
        self._after: Optional[Callable[[ChainContext[T]], Any]] = None
        self._on_error: Optional[Callable[[ChainContext[T], Optional[BaseException]], Any]] = None
        self._log("ChainExecutor", "链式执行器初始化完成（已捕获调用方信息）")

    # ------------------------------------------------------------- 配置

    def with_service(self, key: Any, service: Any) -> "ChainExecutor[T]":
        """注册一个服务（键可为类型或字符串名），步骤内 ``ctx.get_service(key)`` 取用。"""
        if self._ctx.has_error:
            return self
        self._ctx.put_service(key, service)
        self._log("WithService", f"服务注册完成：{key}")
        return self

    def with_parameters(self, parameters: Optional[Mapping[str, Any]]) -> "ChainExecutor[T]":
        """写入链路入参，键值在整个流程内共享。"""
        if self._ctx.has_error:
            return self
        if parameters:
            self._ctx.parameters.update(parameters)
        self._log("WithParameters", "参数初始化完成")
        return self

    def on_before(self, hook: Callable[[ChainContext[T]], Any]) -> "ChainExecutor[T]":
        """产出结果前钩子（在 :meth:`execute` 内运行），抛异常即判定链路失败。

        链上步骤是即时执行的，本钩子拦不住前面已跑过的步骤；前置检查请放链首的
        :meth:`validate`。
        """
        self._before = hook
        return self

    def on_after(self, hook: Callable[[ChainContext[T]], Any]) -> "ChainExecutor[T]":
        """执行后钩子，无论成败都会运行，且其异常不影响已产出的结果。"""
        self._after = hook
        return self

    def on_error(self, hook: Callable[[ChainContext[T], Optional[BaseException]], Any]) -> "ChainExecutor[T]":
        """失败钩子，仅在链路失败时运行，第二个入参为导致失败的异常。"""
        self._on_error = hook
        return self

    # ------------------------------------------------------------- 步骤

    def init_data(self, data: Optional[T]) -> "ChainExecutor[T]":
        """装载业务模型。"""
        if self._ctx.has_error:
            return self
        self._ctx.data = data
        self._log("InitData", "模型初始化完成")
        return self

    def validate(self, rule: Callable[[Optional[T]], bool], message: str = "模型验证不通过") -> "ChainExecutor[T]":
        """自定义业务规则校验，``rule`` 返回假值即失败并使用 ``message`` 作为提示。"""
        if self._ctx.has_error:
            return self
        try:
            if not rule(self._ctx.data):
                raise CustomValidationException(message)
            self._log("ValidateModel", "验证通过")
        except CustomValidationException as ex:
            self._set_error(str(ex))
        except Exception as ex:
            self._set_error(f"验证异常：{_detail(ex)}")
        return self

    def validate_annotations(self, validator: Optional[Callable[[Optional[T]], Any]] = None) -> "ChainExecutor[T]":
        """按模型自身的声明式约束校验。

        未显式传 ``validator`` 时，对 pydantic v2/v1 模型重跑一次校验；
        没有可用实现则本步骤失败并给出提示。数据为空时跳过本步骤。
        """
        if self._ctx.has_error or self._ctx.data is None:
            return self
        try:
            _annotations.run(self._ctx.data, validator)
            self._log("ValidateAnnotations", "特性验证通过")
        except CustomValidationException as ex:
            self._set_error(str(ex))
        except Exception as ex:
            self._set_error(f"注解验证失败：{_detail(ex)}")
        return self

    def process(self, action: Callable[[ChainContext[T]], Any]) -> "ChainExecutor[T]":
        """业务处理步骤，可读改 ``ctx.data``、写 ``ctx.items``。

        抛出 :class:`CustomValidationException` 可按自定义提示语中断后续链路。
        """
        if self._ctx.has_error:
            return self
        try:
            action(self._ctx)
            self._log("Process", "业务逻辑处理完成")
        except CustomValidationException as ex:
            self._set_error(str(ex))
        except Exception as ex:
            self._set_error(f"处理失败：{_detail(ex)}")
        return self

    def use_transaction(self, action: Callable[[ChainContext[T]], Any]) -> "ChainExecutor[T]":
        """事务包裹：步骤内任何异常都中断链路并记录为回滚。

        本类不实现事务本身，请在 action 里用 ``session.begin()`` /
        ``@transaction.atomic`` 等真实事务边界，本方法负责把异常转成链路失败。
        """
        if self._ctx.has_error:
            return self
        try:
            action(self._ctx)
            self._log("UseTransaction", "事务逻辑执行成功（自动提交）")
        except Exception as ex:
            self._set_error(f"事务回滚：{_detail(ex)}")
        return self

    # ------------------------------------------------------------- 执行

    def execute(self) -> ChainResult[T]:
        """汇总链路状态并产出结果，异常在这里被隔离，不会抛出到调用方。"""
        failure: Optional[BaseException] = None
        try:
            if self._before is not None:
                self._before(self._ctx)
            if self._ctx.has_error:
                raise CustomValidationException(self._ctx.error_message)
            return ChainResult.success(self._ctx.data, self._ctx, self._logs, self._elapsed_ms())
        except Exception as ex:  # 异常隔离是本框架的核心职责
            failure = ex
            if not self._ctx.has_error:
                self._set_error(_detail(ex))
            return ChainResult.failure(self._ctx.error_message, self._ctx, self._logs, self._elapsed_ms())
        finally:
            try:
                if self._ctx.has_error and self._on_error is not None:
                    self._on_error(self._ctx, failure)
                if self._after is not None:
                    self._after(self._ctx)
            except Exception:  # 钩子异常不污染业务结果，日志里已有链路信息
                pass

    # ------------------------------------------------------------- 内部

    def _set_error(self, message: str) -> None:
        self._ctx.mark_error(message)
        self._log("Error", message, ok=False)

    def _log(self, step: str, message: str, ok: bool = True) -> None:
        now = datetime.now()
        stamp = f"{now:%Y-%m-%d %H:%M:%S}.{now.microsecond // 1000:03d}"
        self._logs.append(f"[{stamp}] [{self._caller}] [{step}] {'OK' if ok else 'FAIL'} | {message}")

    def _elapsed_ms(self) -> int:
        return int((time.perf_counter() - self._start) * 1000)
