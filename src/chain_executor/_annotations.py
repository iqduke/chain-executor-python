"""注解校验桥接（可选依赖）。

核心链路不依赖任何第三方库；只有调用 :meth:`ChainExecutor.validate_annotations`
时才尝试导入 pydantic。也可以直接传入自己的校验函数，例如::

    executor.validate_annotations(lambda m: m.full_clean())   # Django form / DRF serializer
"""

from __future__ import annotations

from typing import Any, Callable, Optional


def run(target: Any, validator: Optional[Callable[[Any], Any]] = None) -> None:
    """校验 ``target``，不通过时抛出带描述的异常。

    ``validator`` 显式给出时优先使用；否则尝试 pydantic v2/v1 模型。
    """
    if validator is not None:
        validator(target)
        return

    if _is_pydantic_v2_model(target):
        type(target).model_validate(target.model_dump())
        return

    if _is_pydantic_v1_model(target):
        type(target).validate(dict(target), strict=True)
        return

    raise RuntimeError(
        "未检测到可用的注解校验实现：安装 pydantic、使用 pydantic 模型，"
        "或给 validate_annotations 传入 validator 函数"
    )


def _is_pydantic_v2_model(target: Any) -> bool:
    return hasattr(target, "__pydantic_validator__") and hasattr(target, "model_dump")


def _is_pydantic_v1_model(target: Any) -> bool:
    return hasattr(target, "__fields__") and hasattr(type(target), "validate")
