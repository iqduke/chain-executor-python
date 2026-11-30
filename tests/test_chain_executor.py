"""chain_executor 行为测试（stdlib unittest，无第三方依赖）。"""

from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from chain_executor import ChainContext, ChainExecutor, CustomValidationException


@dataclass
class UserCreateModel:
    id: int
    username: str
    age: int
    tags: List[str] = field(default_factory=list)
    extra: Optional[Dict[str, Any]] = None


class ChainExecutorTest(unittest.TestCase):

    def test_rule_failure_short_circuits_later_steps(self):
        processed = []

        result = (
            ChainExecutor()
            .init_data(UserCreateModel(1, "张三", 17))
            .validate(lambda m: m.age >= 18, "年龄必须≥18")
            .validate(lambda m: bool(m.username.strip()), "用户名不能为空")
            .process(lambda ctx: processed.append("process"))
            .use_transaction(lambda ctx: processed.append("transaction"))
            .execute()
        )

        self.assertFalse(result.is_success)
        self.assertEqual("年龄必须≥18", result.error_message)
        self.assertEqual([], processed)
        self.assertIsNone(result.data)
        self.assertGreaterEqual(result.elapsed_ms, 0)

    def test_success_chain_carries_data_items_and_logs(self):
        result = (
            ChainExecutor()
            .with_parameters({"operator": "admin"})
            .init_data(UserCreateModel(1, "张三", 20))
            .validate(lambda m: m.age >= 18)
            .process(lambda ctx: ctx.items.__setitem__("BusinessStep", "用户信息格式化完成"))
            .process(lambda ctx: setattr(ctx.data, "username", "【正式用户】" + ctx.data.username))
            .use_transaction(lambda ctx: ctx.items.__setitem__("saved", True))
            .execute()
        )

        self.assertTrue(result.is_success, result.error_message)
        self.assertEqual("【正式用户】张三", result.data.username)
        self.assertEqual("admin", result.context.parameters["operator"])
        self.assertEqual("用户信息格式化完成", result.context.items["BusinessStep"])
        self.assertIs(True, result.context.items["saved"])
        self.assertGreaterEqual(len(result.logs), 6)
        self.assertIn("InitData", result.logs[2])
        self.assertIn("UseTransaction", result.logs[-1])

    def test_caller_is_captured_in_logs(self):
        model = UserCreateModel(1, "张三", 20)

        plain = ChainExecutor().init_data(model).execute()
        self.assertIn("test_caller_is_captured_in_logs", plain.logs[0])

        # ChainExecutor[T]() 会多一层 typing._GenericAlias.__call__，同样要跳过
        typed = ChainExecutor[UserCreateModel]().init_data(model).execute()
        self.assertIn(f"{__name__}.test_caller_is_captured_in_logs", typed.logs[0])

    def test_transaction_failure_stops_chain(self):
        after_transaction = []

        def save(ctx):
            raise RuntimeError("数据库连接失败")

        result = (
            ChainExecutor()
            .init_data(UserCreateModel(1, "张三", 20))
            .use_transaction(save)
            .process(lambda ctx: after_transaction.append("ran"))
            .execute()
        )

        self.assertFalse(result.is_success)
        self.assertEqual("事务回滚：数据库连接失败", result.error_message)
        self.assertEqual([], after_transaction)

    def test_process_can_abort_chain_with_own_message(self):
        def check_unique(ctx):
            raise CustomValidationException("该用户名已被占用")

        result = (
            ChainExecutor()
            .init_data(UserCreateModel(1, "张三", 20))
            .process(check_unique)
            .execute()
        )

        self.assertFalse(result.is_success)
        self.assertEqual("该用户名已被占用", result.error_message)

    def test_hooks_receive_failure_and_always_run_after(self):
        calls = []
        captured = []

        def on_error(ctx, ex):
            captured.append(ex)
            calls.append("on_error")

        result = (
            ChainExecutor()
            .init_data(UserCreateModel(1, "张三", 20))
            .validate(lambda m: m.age > 60, "年龄必须大于 60")
            .on_error(on_error)
            .on_after(lambda ctx: calls.append("on_after"))
            .execute()
        )

        self.assertFalse(result.is_success)
        self.assertEqual(["on_error", "on_after"], calls)
        self.assertIsInstance(captured[0], CustomValidationException)
        self.assertEqual(result.error_message, str(captured[0]))

        calls.clear()
        ok = ChainExecutor().init_data(UserCreateModel(1, "张三", 20)).on_after(
            lambda ctx: calls.append("on_after")
        ).execute()
        self.assertTrue(ok.is_success)
        self.assertEqual(["on_after"], calls)
        self.assertIs(ok.data, ok.context.data)

    def test_hook_failure_does_not_pollute_result(self):
        result = (
            ChainExecutor()
            .init_data(UserCreateModel(1, "张三", 20))
            .on_after(lambda ctx: 1 / 0)
            .execute()
        )
        self.assertTrue(result.is_success)

    def test_registered_service_is_resolvable_inside_process(self):
        def process(ctx):
            greeter = ctx.get_service("greeter")
            ctx.data.username = greeter("张三")

        result = (
            ChainExecutor()
            .with_service("greeter", lambda name: f"hi {name}")
            .init_data(UserCreateModel(1, "张三", 20))
            .process(process)
            .execute()
        )

        self.assertTrue(result.is_success, result.error_message)
        self.assertEqual("hi 张三", result.data.username)

    def test_null_data_skips_annotation_validation(self):
        result = (
            ChainExecutor()
            .validate_annotations()
            .process(lambda ctx: setattr(ctx, "data", UserCreateModel(2, "李四", 30)))
            .execute()
        )

        self.assertTrue(result.is_success, result.error_message)
        self.assertEqual("李四", result.data.username)

    def test_annotation_validation_with_explicit_validator(self):
        def full_clean(model):
            if model.age < 18:
                raise CustomValidationException("age 年龄必须≥18")

        failed = (
            ChainExecutor()
            .init_data(UserCreateModel(1, "张三", 17))
            .validate_annotations(full_clean)
            .process(lambda ctx: ctx.items.__setitem("ran", True))
            .execute()
        )
        self.assertFalse(failed.is_success)
        self.assertEqual("age 年龄必须≥18", failed.error_message)

        ok = ChainExecutor().init_data(UserCreateModel(1, "张三", 20)).validate_annotations(
            full_clean
        ).execute()
        self.assertTrue(ok.is_success, ok.error_message)

    def test_annotation_validation_without_any_implementation_reports_clearly(self):
        result = ChainExecutor().init_data(UserCreateModel(1, "张三", 20)).validate_annotations().execute()

        self.assertFalse(result.is_success)
        self.assertIn("未检测到可用的注解校验实现", result.error_message)

    def test_context_is_reusable_handle(self):
        executor = ChainExecutor()
        executor.init_data(UserCreateModel(1, "张三", 20))
        result = executor.execute()
        self.assertIsInstance(result.context, ChainContext)


if __name__ == "__main__":
    unittest.main()
