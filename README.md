# chain-executor (Python)

链式业务执行框架，移植自 [ChainExecutor.Solution](https://github.com/iqduke/ChainExecutor.Solution) 的 `ChainExecutor.NetCoreApp` v2.0（Java 版见 [chain-executor-java](https://github.com/iqduke/chain-executor-java)，`com.iqduke:chain-executor`）。

把「初始化 → 校验 → 处理 → 事务」写成一条声明式调用链：任一步失败只记录错误并中断后续步骤，异常不外抛，最终由 `execute()` 汇总成带耗时和全链路日志的结果对象。

## 安装

```bash
# 未发布到 PyPI，从 GitHub 安装：
pip install "chain-executor @ git+https://github.com/iqduke/chain-executor-python.git"
pip install "chain-executor[annotations] @ git+https://github.com/iqduke/chain-executor-python.git"   # 想让 validate_annotations() 自动跑 pydantic
```

Python 3.9+。核心模块只用标准库。

## 用法

```python
from dataclasses import dataclass
from chain_executor import ChainExecutor, CustomValidationException


@dataclass
class UserCreateModel:
    id: int
    username: str
    age: int


def full_clean(model: UserCreateModel) -> None:
    if not model.username or not model.username.strip():
        raise CustomValidationException("username 用户名不能为空")
    if model.age < 18:
        raise CustomValidationException("age 年龄必须≥18")


result = (
    ChainExecutor[UserCreateModel]()
    .with_parameters({"operator": "admin"})
    .init_data(UserCreateModel(1, "张三", 17))
    .validate_annotations(full_clean)          # 传模型自己的校验入口
    .validate(lambda m: m.age <= 120, "年龄必须≤120")
    .process(lambda ctx: ctx.items.__setitem__("BusinessStep", "用户信息格式化完成"))
    .process(lambda ctx: setattr(ctx.data, "username", "【正式用户】" + ctx.data.username))
    .use_transaction(lambda ctx: repo.save(ctx.data))
    .on_error(lambda ctx, ex: logging.warning("创建用户失败: %s", ex))
    .execute()
)

if not result.is_success:
    raise ValueError(result.error_message)
```

实际输出（age=17 校验失败 / age=20 正常通过）：

```text
===== age=17 =====
业务执行失败：age 年龄必须≥18
数据：None
耗时：0 ms
----- 执行日志 -----
[2026-11-30 13:56:30.272] [__main__.run] [ChainExecutor] OK | 链式执行器初始化完成（已捕获调用方信息）
[2026-11-30 13:56:30.272] [__main__.run] [WithParameters] OK | 参数初始化完成
[2026-11-30 13:56:30.272] [__main__.run] [InitData] OK | 模型初始化完成
[2026-11-30 13:56:30.272] [__main__.run] [Error] FAIL | age 年龄必须≥18

===== age=20 =====
业务执行成功
数据：【正式用户】张三
----- 执行日志 -----
[2026-11-30 13:56:30.272] [__main__.run] [ValidateAnnotations] OK | 特性验证通过
[2026-11-30 13:56:30.272] [__main__.run] [ValidateModel] OK | 验证通过
[2026-11-30 13:56:30.272] [__main__.run] [Process] OK | 业务逻辑处理完成
[2026-11-30 13:56:30.272] [__main__.run] [UseTransaction] OK | 事务逻辑执行成功（自动提交）
```

日志第二段 `[__main__.run]` 是构造执行器时的调用方 `模块.函数名`，由栈帧向上跳过本包与 `typing` 的包装帧得到——所以 `ChainExecutor[T]()` 这种带类型参数的写法也能定位到业务函数。

## API

| 方法 | 说明 |
|------|------|
| `init_data(data)` | 装载业务模型 |
| `with_parameters(dict)` | 写入链路入参，`ctx.parameters` 全流程共享 |
| `with_service(key, impl)` | 注册服务，步骤内 `ctx.get_service(key)` 取用 |
| `validate(rule, message="模型验证不通过")` | 自定义规则，`rule` 返回假值即失败 |
| `validate_annotations(validator=None)` | 显式校验入口，或自动识别 pydantic v1/v2 模型 |
| `process(action)` | 业务处理，入参是 `ctx`；抛 `CustomValidationException` 可按自定义提示语中断 |
| `use_transaction(action)` | 事务包裹，异常即记录为回滚并中断链路 |
| `on_before` / `on_after` / `on_error` | AOP 式钩子，均在 `execute()` 内运行；`on_after` 成败都跑且其异常不污染结果 |
| `execute()` | 产出 `ChainResult`：`is_success` / `error_message` / `data` / `context` / `logs` / `elapsed_ms` |

## 与 .NET / Java 版的差异

- **暂不提供 asyncio 版本**。Python 侧要做异步得整条链改成 `async def` + `await`，与同步 API 不能共用一个方法，方向是独立的 `AsyncChainExecutor`。
- **没有内建的字段级注解校验**。Python 的 dataclass 注解只是类型提示、不产生约束，所以 `validate_annotations()` 的主路径是传入模型自己的校验函数（Django `full_clean`、DRF serializer、marshmallow `load` 都直接可用）；模型是 pydantic v1/v2 时才自动重跑一次校验。
- **异常即控制流保留**。和 .NET/Java 一样用异常表达步骤失败，因此步骤函数写普通同步函数即可，不需要像 Go 版那样返回 error。
- **`ChainResult` 额外暴露 `context`**。`items` 里的跨步骤数据在执行结束后可读，否则调用方拿不到。
- **服务键不限于类型**。`with_service` 接受任意可哈希键（类型或字符串名），适配 Python 没有 `Class<T>` 的现状。
- **泛型是提示级的**。`ChainExecutor[T]` 只做类型标注与 IDE 推导，运行时不校验元素类型（JVM 的泛型擦除在这里对应的是 duck typing）。

## 注意事项

- 步骤在方法被调用时就即时执行，`execute()` 只做汇总；`on_before` 因此拦不住前面已跑过的步骤，前置检查请放链首的 `validate`。
- 执行器实例非线程安全（`parameters` 用普通 dict），一条链一个实例，不要复用或跨线程共享。
- 失败即短路：错误产生后所有后续步骤直接跳过，`execute()` 保留第一条错误信息。
- 钩子里不要再抛业务异常，`on_after` / `on_error` 的异常会被吞掉。

## 测试

```bash
PYTHONPATH=src python -m unittest discover -s tests -v    # 12 个用例，无需第三方依赖
```

## 许可

Apache-2.0，与上游 .NET 版一致，见 [LICENSE](LICENSE)。
