# 智能家居项目 AI 开发约定

## 项目与依据

本仓库实现面向单个家庭的智能家居 Web 系统，目标为课程设计优秀档：F1～F5 完整，E1、E3 做深。E2、E4、手机端、多租户、真实硬件接入不在当前范围内。

先读以下文件，再实施当前任务：

1. `2026智能家居系统-课程设计指导书-学生用.docx`：课程硬性要求。
2. `docs/00-课程设计完成方案.md`：总体方案、评分与交付物。
3. `docs/01-产品与交互规格.md`：用户行为与权限。
4. `docs/02-接口与数据契约.md`：跨模块报文与数据。
5. `docs/03-业务规则与状态机.md`：确定的业务语义。
6. `docs/04-任务与验收清单.md`：依赖、开发顺序和证据。

01～04 是对 00 的细化及修订；冲突时执行 01～04 的明确条款。课程硬性要求优先；用户本次授权优先于本文件的工作流程。发现跨文档矛盾，应先做最小一致性修订并记录理由，不自行削减必做功能。

## 当前状态与默认决策

- 2026-12-10第五阶段进度：T00～T12已验收，T13～T17待开始；本轮按用户授权停止于T12。T11/T12模拟互评草稿按本次指定分工生成，不代表真实成员发言或正式课程评审；技术证据见04及对应测试报告。下面12-06及编写日状态保留为历史。
- 2026-12-06阶段进度补充：T00～T10已验收，T11～T17待开始；本轮停止于第四阶段。T02架构评审开发门沿用用户“占位默认通过，不要影响后续开发”的明确授权，尚无真实教师/组员正式结论，不把占位或模拟互评表述为真实课程评审。T03～T10实际技术证据见04及对应报告，原前置核查保留为历史。以下编写日状态为历史基线。
- 本文件编写日为 2026-11-30。仓库当前为规格阶段，没有已经验证可运行的前后端、测试或启动脚本。文档中的命令属于待实现的命令契约，不能声称已经存在或通过。
- 前端 React 19、Vite、JavaScript、Zustand；后端 Python 3.12、FastAPI、SQLAlchemy、Pydantic；MySQL 8 为正式验收数据库；进程内虚拟设备；Docker Compose 单后端 worker。具体依赖版本在 T00 实测后写入锁文件。
- Home3D 尚未完成本仓库的许可与技术验证。不把旧方案中的外部仓库信息当成现状证据。T00 记录固定 commit、来源、许可依据和技术结果；门槛未通过时实现自研 SVG 2D，不复制尚未确认可用的代码。3D 是可选项，不阻塞 F1～F5。
- 仅开发规则解析降级不等于 E3 大模型链路已经验收；无可用接口时如实标注未验证项。

## 目录与依赖

```text
frontend/src/{pages,components,stores,api,floorplan}/
backend/app/api/                 HTTP 与 WebSocket、鉴权、协议转换
backend/app/core/                配置、日志、事件总线、共享协议、依赖装配
backend/app/models/              领域 DTO 与 Pydantic 报文；不得导入 ORM
backend/app/services/strategy/   场景、意图、温控、仲裁；不导入 ORM
backend/app/services/control/    指令编排、延时调度、重试、回写、广播
backend/app/services/device/     Gateway、设备仿真；不感知房间或用户
backend/app/services/catalog/    空间与类型等管理用例，不下发设备命令
backend/app/data/                Repository 协议、ORM、事务、迁移
backend/scripts/check_layers.py
sql/                            建表说明与初始化数据
docs/{contracts,reviews,test-reports,diagrams}/
```

命令路径为 api → strategy → control → device。api 可调用 catalog 管理用例及只读 Repository；catalog 不得依赖 strategy/control/device。strategy/control/catalog 通过注入的 Repository 协议访问数据，禁止导入 SQLAlchemy、ORM 实体或直接构造 SQL。device 不依赖 data。data 不依赖业务服务。core 的装配模块是唯一可以组装具体实现的地方，业务模块不得反向导入装配模块。

协议放 `core/ports/` 或 `data/ports/`，具体 ORM 放 `data/orm/`。策略可通过受限写协议保存决策日志和接管记录，这不等于直接操作数据库。层检查同时检查跨层 import、相对 import 和 ORM 导入；通过 AST 检查不能替代接口与职责评审。

## 不可破坏的约定

- 服务端设备状态为权威，前端只存确认状态及独立的 pending 信息。三处状态共享一个 deviceStore。禁止把设备状态写进平面图文档。
- 所有空间修改走 FloorplanService，同事务更新 JSON 文档与 furniture 投影；禁止路由和前端绕过它分别改表。
- 类型、能力、场景、阈值配置驱动；禁止为新增类型在前端或控制层添加类型名分支。未知类型使用通用图标、盒子和能力控件。
- 所有设备控制，包括手动、场景、环境、自然语言，都走策略入口；大模型只解析意图，不能直接下发命令或执行代码。
- 不提交密钥、明文口令、数据库密码、真实家庭数据、node_modules、数据库卷或生成缓存。敏感连接配置只从环境变量读取，不写 settings 表。日志不得记录 token 或密钥。
- 不以 mock 请求成功代替真实控制闭环。演示模式和故障注入必须标明；HTTP 202 只表示受理。
- 不擅自替换技术栈、增加大型功能、引入未核实许可的素材；常规实现细节自行决策，写明关键假设即可。

## 开发方式

每次读取 04 中一个可执行任务及其前置验收；只实现该任务所需的完整闭环。先核对契约再编码，必要的契约修改与消费方一起提交。任务太大时拆成仍能演示的小任务。不要一次生成全部功能后才联调。

更改后运行与风险匹配的检查：纯文档检查链接与口径；算法检查边界；API 检查校验、鉴权和事务；控制检查故障与幂等；页面检查真实后端流程。没有环境时记录准确阻塞，不把未运行写成通过。不要用与实现逐行同构的测试充数。

## 待实现的统一命令

T01 必须创建并在 README 实测记录以下入口；创建前先检查存在性，不能盲跑不存在的文件。

| 命令 | 契约 |
|---|---|
| `docker compose up --build -d` | 启动 MySQL、后端、前端；健康检查及迁移完成后可用 |
| `./start.ps1` / `bash ./start.sh` | 与 Compose 等价的一键入口；不清库 |
| `./scripts/check.ps1` / `bash ./scripts/check.sh` | lint、层检查、后端测试、前端构建；任一失败返回非零 |
| `./scripts/demo.ps1 -Profile full` / `bash ./scripts/demo.sh full` | 导入完整演示数据；只允许演示环境，重置前显示目标并要求交互确认 |
| `./scripts/demo.ps1 -Profile blank` / `bash ./scripts/demo.sh blank` | 空白空间，保留账号与类型库；同上 |
| `python backend/scripts/check_layers.py` | 静态依赖检查；默认只读 |
| `cd backend` 后 `python -m pytest` | 后端领域、契约、集成测试 |
| `cd frontend` 后 `npm ci`、`npm run lint`、`npm run build` | 锁定安装、静态检查、生产构建 |
| `cd frontend` 后 `npm run test:e2e` | Playwright；README 写明启动测试服务和独立测试库的方法 |

演示重置属于单独操作，启动、测试和迁移不得隐式清空现有数据。新脚本先检查环境和目标库；不得连接未显式配置的数据库。

## 完成标准与协作

完成任务需同时具备：行为符合 01/03、报文符合 02、04 对应验收有证据、相关失败路径验证、README/配置示例/迁移同步、无密钥与临时产物。状态只能记为待开始、进行中、阻塞、已验收；写完代码但未验收仍为进行中。

交付说明包含：行为变化、修改文件、运行命令与结果、未验证项和后续依赖。只陈述实际证据。

main 保持可运行；功能分支 `feature/<模块>`，提交使用 feat/fix/docs/refactor/test 前缀；不强推、不覆盖用户未提交修改。合并按课程要求取得组员评审，每周至少一次互评，记录在 `docs/reviews/`。正常编码和可逆修复无需反复请求许可；未知的团队分工、教学周次、外部服务凭据及正式评审结论不得编造。
