# 智能家居系统

一套面向单个家庭的桌面端智能家居 Web 系统。你可以在浏览器中绘制二维户型图、摆放家具与智能设备、实时查看和控制设备状态，并体验动态温控、一键场景、环境自动联动以及自然语言“家庭助手”。

系统内置虚拟设备与环境模拟器，无需连接真实硬件即可在本地完整运行。

> 更多使用细节可查看 [用户手册](docs/交付/06-用户手册.md) · [现场演示指南](docs/交付/08-答辩与现场演示.md) · [文档总览](docs/交付/README.md)

---

## 核心功能一览

- **二维户型绘制与物品管理**：在 2D 画布上画房间、画墙、拖拽和旋转家具（支持 20cm 网格吸附与端点捕捉、撤销/重做、自动保存）；支持按房间/类别/关键字筛选物品、列表与平面图双向定位，以及空间配置 JSON 的批量导入导出。
- **配置驱动的类型扩展**：管理员可在界面中新增自定义设备类型（如加湿器）、设置开关/数值/枚举能力并创建家具模板；拖入平面图后，控制面板会自动生成对应控件，无需修改代码。
- **设备实时控制与历史追踪**：支持灯、空调、窗帘等设备的实时控制，平面图、设备列表和控制面板三处状态实时同步；支持查看设备状态历史曲线、断线自动重连/轮询降级，以及管理员侧的模拟故障注入（离线、慢响应、失败）。
- **环境仿真与动态舒适温控**：内置温度、湿度、光照、人体存在四类虚拟传感器和室外温度模型，支持倍速仿真与读数注入；空调目标温度根据季节、室内外温度与湿度动态计算，配合滞回区间和最短启停保护避免频繁开关。
- **一键场景与冲突仲裁**：内置“回家”“离家”“睡眠”三种场景，并支持可视化新建自定义场景（含前置条件、延时动作与持续温控）。当多个指令冲突时，系统按 **安全 > 手动控制 > 一键场景 > 环境自动** 的优先级自动仲裁，提供手动接管倒计时、“恢复自动”按钮以及透明的决策日志。
- **家庭助手（自然语言控制）**：用日常中文控制设备或触发场景（例如“把客厅空调调到26度”“执行睡眠模式”）。默认内置本地关键词解析，也支持在后端接入 OpenAI 兼容大模型；遇到歧义会自动追问澄清，涉及多台设备或边界温度时会弹出预览并要求二次确认。

---

## 快速开始

### 环境准备

- **Docker Desktop**（开启 Linux 容器引擎，自带 Docker Compose）
- **Python 3.12**（用于运行本地配置生成与启动校验脚本）

> **提示**：如果本机默认的 `python` 命令不是 Python 3.12（例如指向其他软件自带的 Python），在下面的 PowerShell 命令中加上 `-Python <你的Python3.12路径>`，或在 Bash 中设置 `PYTHON=<你的Python3.12路径>` 即可。

### 方式一：一键体验完整演示环境（推荐）

演示环境使用独立的 Docker Compose 项目 `homeai-demo`、独立数据库 `homeai_demo` 和本地端口 **`8082`**，默认开启虚拟演示与故障模拟功能，不会影响其他环境。

**Windows (PowerShell)：**

```powershell
# 1. 首次运行：生成本地演示配置 .env.demo（自动生成随机密码，不覆盖已有文件）
python -X utf8 scripts/configure.py --demo

# 2. 构建并启动 MySQL、后端和前端服务
./start.ps1 -EnvFile .env.demo

# 3. 导入完整演示数据（包含客厅户型、7 台设备、传感器绑定与 3 个内置场景）
./scripts/demo.ps1 -Profile full -EnvFile .env.demo
```

**macOS / Linux / Git Bash：**

```bash
python3 -X utf8 scripts/configure.py --demo
bash ./start.sh .env.demo
bash ./scripts/demo.sh full .env.demo
```

启动完成后，在浏览器打开 **`http://localhost:8082`** 登录即可体验：

- **默认账号**：管理员为 `admin`，普通成员为 `member`。
- **登录密码**：出于安全考虑，没有固定默认密码。请在项目根目录打开本地生成的 `.env.demo` 文件，查看 `BOOTSTRAP_ADMIN_PASSWORD` 和 `BOOTSTRAP_MEMBER_PASSWORD`。
- **连接确认**：登录后看顶部状态栏显示“实时连接”，即可开始操作或参考 [现场演示指南](docs/交付/08-答辩与现场演示.md) 逐步体验。

### 方式二：日常独立启动（从空白空间开始）

如果你想从零搭建自己的家庭空间，可以使用默认应用配置（独立数据库 `homeai_app`、本地端口 **`8080`**，默认关闭演示故障注入）：

```powershell
# 1. 首次运行：生成本地配置 .env
python -X utf8 scripts/configure.py

# 2. 启动服务（与 docker compose up --build -d 等价）
./start.ps1
```

> Bash 用户可执行 `bash ./start.sh`。启动后访问 **`http://localhost:8080`**，密码在本地 `.env` 中查看。登录后点击“创建空白空间”即可开始绘图。

### 切换演示预设与日常启停

- **导入演示预设（仅限独立演示环境 `.env.demo`）**：
  - 导入完整客厅样例：`./scripts/demo.ps1 -Profile full`（Bash：`bash ./scripts/demo.sh full`）
  - 切换为空白画布（保留账号和类型库，适合演示从零建图）：`./scripts/demo.ps1 -Profile blank`（Bash：`bash ./scripts/demo.sh blank`）
  - **注意**：导入预设会替换当前演示环境的空间布局、场景、绑定、策略与仿真输入，归档旧设备并取消未发送动作，同时保留账号、类型库和历史记录。操作前请先关闭编辑页面，脚本会打印目标项目并要求**逐字输入确认串**后才执行，普通启动和迁移永远不会自动清空或重置数据。
- **日常重启与停止**：
  - 恢复运行：`docker compose --env-file .env.demo up -d --wait`（普通环境省略 `--env-file .env.demo`）
  - 检查状态：`docker compose --env-file .env.demo ps`，或访问 `http://localhost:8082/api/health`
  - 安全停止：`docker compose --env-file .env.demo stop`（**保留数据库卷**，排查常规启动问题时请不要删除数据卷）
- **浏览器 Cookie 提示**：浏览器在同一 `localhost` 域名下会跨端口共享同名会话 Cookie。如果同时打开 `8080` 和 `8082` 等多个本地环境，请使用不同的浏览器配置文件或无痕/隐私窗口。

---

## 页面导览与上手体验

系统提供管理员（`admin`）和普通成员（`member`）两种角色：普通成员可以查看所有页面、手动控制设备、触发场景、使用家庭助手和恢复自动；管理员额外拥有编辑户型、管理类型、配置场景/阈值、调整环境仿真和注入模拟故障的权限。

| 页面入口 | 路径 | 主要用途与体验建议 |
|---|---|---|
| **空间与控制** | `/home` | 主工作台。左侧为家具/设备类型库，中间为 2D 平面图画布，右侧为属性与控制面板。可画房间/画墙、拖入家具、点击设备实时调节开关/亮度/色温/温度/窗帘开合度。 |
| **物品管理** | `/items` | 以列表形式查看全部家具与设备，支持按房间、类别、关键字筛选及在平面图中快速定位；支持完整空间 JSON 导出与“校验 → 预览 → 确认提交”的批量追加导入。 |
| **设备与历史** | `/devices` | 集中查看设备在线状态、当前确认值、最近更新时间与历史记录（数值能力展示折线图，开关/枚举展示事件记录），可勾选查看已归档设备的历史。 |
| **类型管理** | `/types` | 管理员可注册新设备类型与能力（如新增带 `power` 和 `humidity_target` 的加湿器）并创建家具模板，保存后回到首页即可拖放和控制，无需改动代码。 |
| **场景与执行** | `/scenes` | 一键执行“回家”“离家”“睡眠”或新建“观影模式”等自定义场景，实时追踪每个动作的进度与结果，支持取消尚未发出的延时动作。离家模式会自动检查是否全屋无人。 |
| **环境与温控** | `/environment` | 查看各房间温湿度、光照、人体存在及室外温度，支持暂停、1/10/60 倍速仿真、载入高温高湿/睡眠冲突场景和临时读数注入；下方提供清晰的规则命中与仲裁决策日志。 |
| **家庭助手** | `/assistant` | 输入自然语言下发指令，例如“打开客厅灯”“把客厅空调调到26度”“把空调调到17度，把窗帘开合40%”。可随时切换“自动”或“仅关键词”模式。 |
| **策略与绑定** | `/settings` | 管理员配置温控参数、光照/湿度阈值、接管时长、规则优先级，以及每个房间对应的灯、空调、窗帘和传感器绑定；修改保存后下一轮求值立即生效，无需重启。 |

> **小知识——为什么点击开关后会先显示“发送中”？**  
> 本系统坚持以服务端确认状态为准。点击按钮后，后端会先返回受理凭证（HTTP 202），界面在控件旁显示目标值与“发送中”，原确认状态保持不变；待虚拟设备回执写入数据库并通过 WebSocket 推送后，平面图、设备列表和控制面板三处才同步更新。管理员可在右上角故障模拟器中测试“离线 / 失败 / 慢响应”，观察超时、重试、迟到回执和断网轮询的完整反馈。

---

## 可选配置：为家庭助手接入大模型

家庭助手默认工作在“自动”模式：当未配置外部模型时，会自动降级到本地**关键词解析**并明确提示原因，开箱即可离线使用；用户也可以在页面中手动切换为“仅关键词”模式。

如果你有可用的 OpenAI 兼容大模型接口，只需在本地 `.env` 或 `.env.demo` 中填入以下三个环境变量（均为后端私有配置，不会写入数据库或前端代码）：

| 环境变量 | 说明 |
|---|---|
| `NL_MODEL_URL` | OpenAI 兼容的完整 `https://` Chat Completions 接口地址（含路径，不带查询参数和用户信息） |
| `NL_MODEL_KEY` | 接口提供方签发的 Bearer API 密钥（仅填密钥本身） |
| `NL_MODEL_NAME` | 模型 ID（需支持返回 JSON 对象） |

修改配置后，重新构建并启动前后端容器即可生效（保留原有数据库卷）：

```powershell
docker compose --env-file .env.demo up -d --build --wait backend frontend
```

**安全与降级说明**：
- 模型仅负责将自然语言解析为结构化意图，不能直接控制设备或执行代码；所有动作仍由后端统一完成实体匹配、权限校验、参数范围检查与风险二次确认。
- 请求总超时为 3 秒，不重试、不跟随重定向；配置缺失、网络错误、超时或输出不合规范时自动降级到关键词模式。
- 启用外部模型时会向接口发送当前指令及房间名、设备名、能力列表和场景名称，请使用合成数据演示，避免输入个人隐私。
- 提示：本仓库默认不附带外部模型密钥，真实第三方模型接口的解析效果需由使用者配置自身凭据后实测验证。

---

## 技术栈与项目结构

### 技术栈

| 模块 | 选型 | 说明 |
|---|---|---|
| 前端 | React 19 + Vite 8 + JavaScript + Zustand | 单一 `deviceStore` 管理设备实时状态，保证多视图一致 |
| 平面图 | 自研 SVG 2D 编辑器 | 厘米坐标系、网格/端点捕捉、实时状态叠加，不混入设备运行态 |
| 后端 | Python 3.12 + FastAPI + SQLAlchemy + Pydantic | 异步单 worker 服务，同时运行调度器与虚拟设备仿真 |
| 数据库 | MySQL 8.0 + Alembic | 统一增量迁移脚本，持久化空间、设备状态、命令与决策日志 |
| 实时通信 | WebSocket (`/ws/state`) + 轮询降级 | 推送设备、命令、场景、环境与配置变更，断线自动重连并全量对齐 |
| 部署 | Docker Compose + Nginx 同源代理 | 前端静态资源与 `/api`、`/ws` 同源代理，仅前端监听本机端口 |

### 目录结构与分层架构

```text
.
├── frontend/                   前端应用
│   ├── src/
│   │   ├── pages/              各业务页面
│   │   ├── components/         通用控件、控制面板、弹窗等组件
│   │   ├── floorplan/          自研 SVG 2D 平面图模块
│   │   ├── stores/             前端状态管理（含共享 deviceStore）
│   │   └── api/                集中式 HTTP / WebSocket 客户端
│   └── tests/                  Playwright 端到端测试套件
├── backend/                    后端应用
│   ├── app/
│   │   ├── api/                接口层：HTTP 路由、WebSocket、登录鉴权与协议转换
│   │   ├── services/
│   │   │   ├── strategy/       策略层：场景求值、动态温控、冲突仲裁、意图解析
│   │   │   ├── control/        控制层：指令编排、延时调度、串行队列、重试与状态回写
│   │   │   ├── device/         设备层：DeviceGateway 抽象、虚拟设备与环境模拟器
│   │   │   └── catalog/        管理用例：FloorplanService 空间唯一写入口、类型与认证管理
│   │   ├── data/               数据层：Repository 协议与 ORM 实现、事务与 Alembic 迁移
│   │   ├── models/             领域 DTO 与 Pydantic 报文模型（不依赖 ORM）
│   │   └── core/               环境配置、安全原语、事件总线与依赖装配
│   ├── scripts/                静态层检查、契约导出、数据库迁移等工具脚本
│   └── tests/                  pytest 单元、契约与集成测试
├── scripts/                    配置生成、环境校验、演示切换与统一检查脚本
├── sql/                        数据库表结构与迁移说明
├── docs/                       接口契约、架构图、用户手册与课程文档
├── docker-compose.yml          容器编排定义
├── start.ps1 / start.sh        一键启动脚本（PowerShell / Bash）
└── .env.example                环境变量模板
```

**五层单向依赖规则**：所有设备控制（手动操作、一键场景、环境自动联动、家庭助手）都经由统一入口单向流动：

```text
前端页面 ──▶ api（接口层） ──▶ strategy（策略层） ──▶ control（控制层） ──▶ device（设备层）
```

- 空间与类型修改统一经过 `FloorplanService`（`catalog`），在同一数据库事务内同步平面图文档与物品/设备关联，不把实时设备状态写入平面图文档。
- 业务服务通过抽象协议访问数据层，禁止直接导入 ORM 实体或跨层调用；依赖约束由 `backend/scripts/check_layers.py` 自动检查。

---

## 开发与测试命令

为防止测试误改日常数据或演示数据，测试使用独立的配置文件 `.env.test`（独立 Compose 项目与测试数据库 `homeai_test`、本地端口 **`8081`**），检查脚本会自动拒绝非测试环境目标。

### 常用命令速查

| 场景 | Windows (PowerShell) | macOS / Linux / Git Bash |
|---|---|---|
| 一键启动（日常） | `./start.ps1` 或 `docker compose up --build -d` | `bash ./start.sh` 或 `docker compose up --build -d` |
| 一键启动（演示） | `./start.ps1 -EnvFile .env.demo` | `bash ./start.sh .env.demo` |
| 导入完整演示数据 | `./scripts/demo.ps1 -Profile full` | `bash ./scripts/demo.sh full` |
| 重置为空白演示画布 | `./scripts/demo.ps1 -Profile blank` | `bash ./scripts/demo.sh blank` |
| 一键代码检查与后端测试 | `./scripts/check.ps1` | `bash ./scripts/check.sh` |
| 静态分层依赖检查 | `python backend/scripts/check_layers.py` | `python3 backend/scripts/check_layers.py` |
| 单独运行后端测试 | `cd backend` 后 `python -m pytest`（需先配置独立测试库环境） | 同左 |
| 前端安装 / 检查 / 构建 | `cd frontend` 后依次 `npm ci`、`npm run lint`、`npm run build` | 同左 |
| 端到端浏览器测试 | `cd frontend` 后 `npm run test:e2e`（需先启动测试服务） | 同左 |

### 运行自动化检查与端到端测试

端到端测试需要本机安装 **Node 22**、**npm**、**Chrome** 和 **Edge**。

```powershell
# 1. 首次运行：生成独立测试配置 .env.test（端口 8081，不覆盖已有文件）
python -X utf8 scripts/configure.py --test

# 2. 运行统一检查（依次执行 Ruff、分层检查、契约校验、数据库迁移、pytest、前端 lint 与 build）
./scripts/check.ps1

# 3. 启动测试服务（统一检查期间会暂停在线测试 worker，运行 E2E 前需重新拉起）
./start.ps1 -EnvFile .env.test

# 4. 向测试库补充自动化场景与传感器的虚拟测试样本（幂等追加，不清空库）
docker compose --env-file .env.test exec -T backend python -m scripts.stage5_fixture

# 5. 运行 Playwright 端到端测试
$env:E2E_ENV_FILE = ".env.test"
$env:E2E_EVIDENCE_PREFIX = "local-" + (Get-Date -Format yyyyMMddHHmmss)
Set-Location frontend
npm ci
npm run test:e2e
Set-Location ..
```

> **提示**：
> - 如需在测试容器外单独运行 `cd backend` + `python -m pytest`，请先在独立的 Python 3.12 虚拟环境中按 `backend/requirements.lock` 安装依赖，并显式设置独立的测试数据库环境变量（未显式配置时测试会拒绝连接）。
> - 修改后端 API 报文或路由后，可使用下述命令同步更新接口契约（在项目根目录执行）：
>   ```powershell
>   docker compose --env-file .env.test run --rm --no-deps --volume "$((Get-Location).Path -replace '\\','/')/docs/contracts:/contracts" backend python -m scripts.export_contracts --output /contracts
>   ```
> - 前端本地热更新开发可执行 `cd frontend && npm run dev`，开发代理默认指向 `http://127.0.0.1:8000`，需同时启动对应 `APP_ORIGIN` 的本地后端。

---

## 安全、边界与来源说明

- **安全机制**：所有密钥和数据库连接参数仅从环境变量读取，`.env*`、数据库卷和构建缓存均不纳入版本控制。登录会话使用 `HttpOnly`、`SameSite=Strict` Cookie，写接口校验 `X-CSRF-Token`，HTTP 与 WebSocket 均校验同源 `Origin`。密码经加盐哈希存储，日志不记录 token 或密钥。
- **使用边界**：
  - 当前版本专注于单家庭桌面端（1366×768 及以上分辨率）与进程内虚拟设备仿真，暂不包含真实硬件接入、手机端适配、多租户或 3D 视图。
  - 后端设计为单 worker 模式（保证进程内设备仿真、调度与状态一致性）。
  - `APP_ORIGIN` 必须与浏览器实际访问的地址完全一致（不含末尾斜杠）；如部署到 HTTPS 环境，必须前置 TLS 反向代理并将 `COOKIE_SECURE` 设为 `true`（`APP_ENV=production` 时拒绝明文 HTTP）。
- **开源与素材声明**：
  - 2D 平面图编辑器为项目自研 SVG 实现，未复制 Home3D / `Home_View` 的代码或资源。
  - 系统内的家具、设备示意图和图标均为本地自绘，不依赖外部图床，也不分发第三方字体文件。
  - 前后端依赖版本分别由 `frontend/package-lock.json` 和 `backend/requirements.lock` 锁定管理。

---

## 文档导航

- [用户手册](docs/交付/06-用户手册.md)：安装、建图、设备控制、场景、环境联动、家庭助手与常见故障排查
- [现场演示与答辩指南](docs/交付/08-答辩与现场演示.md)：完整演示流程与常见问题说明
- [课程交付文档索引](docs/交付/README.md)：可行性、需求、概要/详细设计、测试报告与演示材料汇总
- [OpenAPI 接口契约](docs/contracts/openapi.json) · [WebSocket 事件定义](docs/contracts/events.schema.json)
- [数据库迁移与结构说明](sql/README.md) · [环境变量模板](.env.example)
