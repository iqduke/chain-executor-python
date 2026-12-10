# chain-executor AI 编码规范（强制）

适用范围：本目录下 `java/`、`python/`、`go/`、`cshape/` 四个子仓库的一切 AI 辅助改动。
优先级：本文件 > 各仓库 README > 通用编码习惯。条款与需求冲突时，停下来向维护者确认，禁止绕过实现。

本框架是多语言移植的同一制品，语义基准为 .NET `ChainExecutor.NetCoreApp` v2.0。
`cshape/` 目录曾有多处违反本规范的债务，已于 2026-12-10 清偿（见附录 B）；其历史违规形态仍作为反面样本警示，不得模仿。

---

## 1. 语义红线（行为契约，违反即 bug）

以下语义已被测试钉住。要改语义：先改测试、说明理由、经维护者确认，否则禁止。

1. **步骤即时执行**：链上方法在被调用时就执行，`execute()` / `Execute()` 只做汇总。
   禁止改成惰性求值或延迟收集。钉住：Go `TestBeforeHookRunsAtExecuteTime`。
2. **onBefore 拦不住已跑过的步骤**（第 1 条的直接推论）。前置检查必须放链首的
   `validate`。禁止把"修复这个时序"当优化提交。
3. **失败即短路**：错误产生后所有后续步骤跳过，结果保留**第一条**错误信息。
   每个步骤方法必须先检查 `hasError`；禁止覆盖首错、禁止失败后继续执行。
   钉住：各版本 short-circuit 用例；`execute()` 内 `if (!hasError)` 守卫。
4. **异常隔离**：步骤异常收敛进结果对象，不外抛。调用方**必须**先检查
   `isSuccess` / `IsSuccess()` 再使用数据；禁止丢弃结果对象继续业务。
5. **钩子契约**：`onAfter` 成败都运行，其异常不得污染已产出的结果；`onError`
   仅在失败时运行。钩子内禁止抛业务异常，只做清理/埋点。
   钉住：各版本 hooks 用例、Go `TestHookErrorAndPanicAreIgnored`。
6. **实例一次性**：执行器非线程安全，一条链一个实例，用完即弃。禁止复用、
   禁止跨线程/goroutine 共享，禁止为"复用"引入静态可变状态。
7. **useTransaction 不是真事务**：本框架只负责把异常转成链路失败。真实事务
   边界必须写在 action 内部（`TransactionTemplate` / `sql.Tx` / `session.begin()` /
   `@transaction.atomic`）。禁止在文档、注释、命名中宣称框架提供自动回滚；
   禁止给 lambda 套 `@Transactional` 并宣称生效（代理自调用不生效）。
8. **失败数据如实为 null/零值**：禁止在成功路径凭空制造空对象。
   反面样本：C# `Data ?? new TData()`。
9. **参数合并写入**：`withParameters` 向现有字典合并，禁止整体替换。
   反面样本：C# `WithParameters` 直接赋值替换。
10. **null 参数显式失败**：`validate` / `process` 等收到 null 委托时必须报错，
    禁止静默跳过——静默跳过校验比崩溃更危险。
    反面样本：C# `if (validate == null) return this`。

## 2. API 与依赖约束

1. **核心链路零第三方依赖**：Java 仅 JDK（validation-api 必须 `optional`），
   Python / Go 仅标准库。校验实现必须经可选依赖 + 懒加载桥接类或接口注入：
   范式见 Java `AnnotationValidator`、Go `AnnotationsValidator`、Python `_annotations`。
2. **禁止在同步类上混入异步方法**。需要异步时独立成 `AsyncChainExecutor`。
   禁止 sync-over-async。反面样本：C# `Execute() = ExecuteAsync().GetAwaiter().GetResult()`。
3. **结果对象不可变**：logs 必须拷贝/快照后交出。范式：Java `unmodifiableList`、
   Python frozen dataclass + tuple、Go `copy`。禁止与执行器共享可变引用。
4. **禁止空方法/无实质作用的 API**。反面样本：Framework 版 `Comment` / `CommentAsync`。
5. **禁止为不可能发生的场景写防御代码**：纯赋值不包 try/catch。
   反面样本：C# / Framework 版 `InitData`。校验只放在系统边界（用户输入、外部 API）。

## 3. 文档诚实条款

1. README 必须包含「注意事项 / 限制」章节，至少如实声明：非线程安全、步骤即时
   执行时序、useTransaction 非真事务、暂不提供异步。
2. **每条能力声明必须有可运行测试背书**。禁止不可验证的营销话术：
   "企业级"、"生产级可直接上线"、"完美支持"、"完全向后兼容"、"线程安全支持高并发"。
   反面样本：cshape README 特性表。
3. 与 .NET 基准的每处差异必须写进「与 .NET 版的差异」清单并说明原因。
   范式：java / python / go 三份 README。
4. 安装/依赖指令必须与实际发布状态一致；未发布的包写本地构建安装命令，
   禁止虚构 `pip install` / `go get` 可用性。

## 4. 测试条款

1. **测试是 executable spec**：第 1、2 节每条语义都要有对应断言测试；新增语义先写测试。
2. **禁止演示冒充测试**：无断言、靠 `Console.WriteLine` / `print` 看输出、
   "故意抛异常看效果"的代码不是测试。反面样本：`cshape UnitTest2`（实测必红）。
3. 测试名描述行为（`transactionFailureStopsChain`），禁止编号命名（`Test2`）。
4. 提交前必须实际运行并通过：
   - java：`mvn test`（本机离线模板见附录 A）
   - python：`PYTHONPATH=src python -m unittest discover -s tests`
   - go：`go test ./...`（本机无 SDK 时，必须在提交说明中显式声明"Go 版未本地验证"）
   - cshape：`dotnet test`
5. 禁止带着红测试提交；禁止靠删断言、跳过用例、放宽断言把测试改绿。
6. 四仓库的 GitHub Actions CI 必须保持绿；禁止靠删测试步骤、`continue-on-error`、
   缩小矩阵等方式把流水线改绿。

## 5. 代码风格

1. **注释只写 WHY**：隐藏约束、反直觉语义、特定 bug 的 workaround。
   禁止解释 WHAT 的逐行注释和逐属性 docstring 填充。
   反面样本：Framework 版 `/// 执行是否成功` 式注释。
2. 命名遵循各语言惯例（Java camelCase / Python snake_case / Go PascalCase / C# PascalCase），
   但四版本 API 语义必须对齐。
3. 错误信息口径保持现状：普通异常加「验证异常：」「处理失败：」「事务回滚：」前缀；
   主动中断（`CustomValidationException` / `ValidationFailure`）的 message 原样进入结果。
4. 日志行格式保持 `[时间] [调用方] [步骤] OK/FAIL | 消息`，四版本一致。

## 6. 跨版本同步

1. 语义改动必须四版本同步落地；做不到时在各 README 差异清单显式记录原因，
   禁止静默分叉。
2. 同一语言内禁止存在两份分叉的核心源码。反面样本：cshape `ChainExecutor.Framework`
   与 `ChainExecutor.NetCoreApp` 各一份 `ChainExecutorCore.cs` 且 API 已分叉。
3. 已知未对齐项见附录 B；修复前不得以"现状如此"为由在新代码中复制分叉行为。
4. **本规范在每个子仓库根的 `AGENTS.md` 有逐字副本**（顶层目录非 git 仓库，副本才是版本化载体）。
   修改本规范必须五处同步（顶层 + 4 仓库），禁止静默分叉。

## 7. 提交前 checklist

- [ ] 对应版本测试全绿（无法本地验证的版本已显式声明）
- [ ] 核心链路未新增第三方依赖
- [ ] README 限制章节仍准确；新限制已写入
- [ ] 语义改动已四版本同步，或差异已记录
- [ ] 构建产物未入库，`git status` 干净
- [ ] 提交信息遵循 `feat/fix/docs/refactor(scope): 描述`

---

## 附录 A：本机验证命令（Windows / Git Bash）

```bash
# Java（mvn 不在 PATH，用 IntelliJ 自带 Maven + JDK21 + 离线）
JAVA_HOME="C:\Users\wangqing\.jdks\ms-21.0.12" \
"/d/App/JetBrains/IntelliJ IDEA Ultimate 2/plugins/maven-plugin/lib/maven3/bin/mvn" \
  -s /d/maven-repository/settings.xml -f java/pom.xml test -o

# Python
cd python && PYTHONPATH=src python -m unittest discover -s tests

# Go（SDK 1.27.5 解包于 D:\App\go1.27.5\Go，已入用户 PATH；旧 shell 未生效时用全路径）
cd go && go vet ./... && go test ./...

# C#
cd cshape/ChainExecutor && dotnet test
```

## 附录 B：债务清偿记录与剩余项

2026-12-10 按本规范清偿（见各仓库同日提交）：

| 原违规 | 违反条款 | 修复 |
|--------|---------|------|
| cshape `UnitTest2.cs` 演示冒充测试 | 4.2 / 4.3 | 删除，重写为 14 个断言用例 `ChainExecutorTest.cs`，`dotnet test` 全绿 |
| cshape README 营销话术、虚假线程安全声明 | 3.1 / 3.2 | 重写为诚实文档（限制、差异、真实测试命令） |
| cshape Framework 与 NetCoreApp 核心分叉 | 6.2 | Framework 项目退役删除（经维护者确认），NetCoreApp 为唯一核心 |
| cshape `Execute()` sync-over-async | 2.2 | 同步路径独立实现；设置异步钩子时显式抛 `InvalidOperationException` |
| cshape `WithParameters` 替换而非合并 | 1.9 | 改为合并，测试钉住 |
| cshape `Data ?? new TData()` 凭空造对象 | 1.8 | 如实返回 null，测试钉住 |
| cshape null 委托静默跳过 | 1.10 | 显式记为链路失败，测试钉住 |
| cshape catch 无条件 SetError 覆盖首错 | 1.3 | 加 `!HasError` 守卫，测试钉住 |
| cshape `Process` 给 CustomValidationException 加前缀 | 5.3 | 透传原消息，测试钉住 |
| go `NewValidationFailure` 纯消息被 Sprintf 破坏 | 5.3 | 拆为 `NewValidationFailure`（纯消息原样）/ `NewValidationFailuref`（格式化），测试钉住 |
| go `OnBefore` 失败时跳过 | 6.1 | 无条件运行且守卫首错，与 Java/Python/C# 对齐，测试钉住 |
| python/go/java README 虚构安装可用性 | 3.4 | 改为本地安装/引用指令 |
| 规范未版本化 | — | 四仓库根各入库一份逐字副本（6.4） |
| 无 CI | 4.4 | 四仓库各加 GitHub Actions 工作流（push/PR 触发，跑各自测试命令） |
| CI 首跑红：python 3.9 在 ubuntu-latest 无构建、go vet 把纯消息构造器误判为 printf 包装器 | 4.6 | 3.9 钉 ubuntu-22.04；构造器拆分纯消息/f 变体（见上行） |
| go 本机无 SDK，无法本地验证 | 4.4 | 安装 Go 1.27.5（MSI 管理解包到 `D:\App\go1.27.5`，已入用户 PATH），本地 `go vet` 干净、`go test` 15/15 绿 |

剩余债务：无（2026-12-10 起四语言均可本地验证）。