# 智能家居系统

单家庭桌面 Web 应用。支持二维建图、类型配置、物品管理、虚拟设备控制与历史、场景、环境联动和家庭助手。[交付索引](docs/交付/README.md) · [用户手册](docs/交付/06-用户手册.md) · [T16 验收](docs/test-reports/T16.md) · [T17 交付核对](docs/test-reports/T17.md)

T00～T14 已验收。T02 为占位授权。T15 缺真实模型实测，T16 和 T17 保留前置门，均阻塞。按课程条件 33/35 项通过。A27 的真实提供方路径未执行，N02 在本机达标，缺独立局域网客户端。模拟互评不能代替课程评审。

## 快速演示

在仓库根目录用 PowerShell，预先启动 Docker Desktop 的 Linux 引擎。需要 Docker Compose 和 Python 3.12。`$py` 指向本机实际解释器。默认演示使用独立项目 homeai-demo、库 homeai_demo 和本地端口 8082。运行前确认 Docker 指向本机，确认目标端口及项目名未被其它服务占用。

```powershell
Set-Location D:\homeai
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
# 仅首次生成。已有文件时先检查目标，跳过生成
& $py -X utf8 scripts/configure.py --demo
./start.ps1 -EnvFile .env.demo -Python $py
# 仅在明确要替换演示内容时执行
./scripts/demo.ps1 -Profile full -EnvFile .env.demo -Python $py
```

**导入会替换当前演示空间、场景、绑定、策略和仿真输入，归档旧设备并取消未发送动作。保留账号、类型库和历史。未保存修改会丢失，操作无法撤销。** 先备份、关闭编辑页。核对打印的项目、库、档位和地址，逐字输入现场显示的确认串。其他输入或 EOF 取消。前后端短暂停止，成功后等待服务恢复。仅接受本机 development、DEMO_MODE=true、项目名以 `-demo` 结尾且库名以 `_demo` 结尾的独立目标。启动、迁移和测试均不调用导入。

- `full` 创建合成客厅、墙、沙发、灯、空调、窗帘、四种传感器、绑定和三个场景。打开 [演示台](http://localhost:8082)，以 admin 登录，使用本机 .env.demo 的初始化口令。普通成员是 member。先看“实时连接”，再按 [现场步骤](docs/交付/08-答辩与现场演示.md) 运行。不同 localhost 端口共享同名 cookie，请分开浏览器配置。
- 从零建图时另行执行 `./scripts/demo.ps1 -Profile blank -Python $py` 并再次核对影响。已有空间时改用“绘制房间”。Bash 可用 `bash ./start.sh .env.demo`、`bash ./scripts/demo.sh full .env.demo` 或 `bash ./scripts/demo.sh blank .env.demo`，用 PYTHON 指定解释器。
- 日常恢复只运行 `docker compose --env-file .env.demo up -d --wait`。用 `docker compose --env-file .env.demo ps` 和 [健康检查](http://localhost:8082/api/health) 确认，登录后核对版本及历史。停用时 `docker compose --env-file .env.demo stop`。不要删除卷。误重置须从事前的卷备份在独立项目恢复，空间导出无法还原历史和场景。完整卷恢复未实测。

单房间、单灯的真实链路为页面→API→策略→控制→进程内虚拟设备→MySQL→WebSocket→页面。平面图、设备列表、面板共享deviceStore，确认值与pending分开；HTTP202仅受理。支持灯的开关/亮度/色温、持久requestId幂等、每设备串行、三次实际下发、超时、迟到ACK、断线轮询、未完成命令刷新与后端恢复。

## 启动与显式单灯种子

前置：Docker Desktop Linux引擎、Compose。后端Python3.12单worker，前端React19/Vite/JavaScript/Zustand；MySQL8.0.44。本机PATH的python属于LibreOffice，以下使用实测独立解释器，不改变全局PATH。

```powershell
Set-Location D:\homeai
# 仅在没有.env时运行；生成随机配置，不输出口令，不覆盖已有文件。
& 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe' -X utf8 scripts/configure.py
./start.ps1 -Python 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe'
```

本地已有 .env 时跳过生成。打开[家居控制台](http://localhost:8080)，账号名默认admin/member；密码仅在本地被Git忽略的.env的BOOTSTRAP_*_PASSWORD中查看，没有固定默认口令。登录、刷新恢复与退出均由服务端会话验证。

旧单灯最小示例仅限另建的合成环境。在本地.env设置DEMO_MODE=true（只用于非生产虚拟演示），再运行以下两步。种子命令独立于启动，只在没有home空间时创建；已有空间全部保留，不重置、不导入full/blank。

```powershell
docker compose up --build -d --wait
docker compose exec -T backend python -m scripts.seed_single_light
```

启动等价入口是`docker compose up --build -d`、`./start.ps1`或`bash ./start.sh`。迁移和账号初始化只增量执行；已有密码/角色/会话不覆盖。只有前端绑定127.0.0.1:8080，MySQL/后端不发布主机端口。`docker compose stop`保留持久卷。不要删除卷排查普通启动问题，也不要修改已有库的连接口令来尝试初始化。

APP_ORIGIN必须是浏览器实际访问的单一origin，如http://localhost:8080，不带末尾斜杠；改用127.0.0.1或改端口须同步该值。HTTPS必须COOKIE_SECURE=true，production拒绝HTTP。实际TLS部署尚未验证。

## 第六阶段 E1 仲裁与接管

沿用下方环境与场景演示数据，或由管理员在「策略与绑定」为房间选择受控设备、能力和传感器。普通成员可以查看配置、操作设备及恢复自动。保存阈值后下一轮生效。修改绑定需等待新读数，移动设备后请核对失效提示并重新保存。

- 在「环境与温控」注入有人和 0 lx，执行「睡眠」，查看照明命中和场景接管的抑制原因。
- 夏季室温 26℃、室外 30℃、湿度 80% 时手动关闭空调，在设备面板查看真实时间倒计时。点击「恢复自动」后按新读数判断，最短启停间隔结束前仍会等待。
- 在「环境与温控」筛选设备，查看最近 12 次决策变化。设备最终状态以确认回写为准。

参见[第六阶段设计](docs/13-第六阶段详细设计.md)、[操作手册](docs/12-用户手册初稿.md)、[T13 验收证据](docs/test-reports/T13.md)和[模拟互评](docs/reviews/T13-组员互评.md)。使用原有 0005 迁移，无新增环境变量。独立测试服务就绪后在 frontend 执行 `npm run test:e2e -- arbitration.spec.js`，先将环境变量 `E2E_EVIDENCE_PREFIX` 设为 `t13-browser`，避免覆盖旧报告。该测试会修改独立库的仿真输入和设备状态，结束时恢复配置并暂停仿真。

## 第五阶段环境与场景演示

现有单灯空间可显式追加合成配置（DEMO_MODE=true，非生产；无空间/房间则先建立）：

```powershell
docker compose exec -T backend python -m scripts.stage5_fixture
```

该命令仅向第一个现有房间追加标注“第五阶段演示”的灯、空调、窗帘与四类传感器，保存语义绑定和三个内置场景；重复运行保留既有配置，不清库，不改已有物品或其状态。其他房间缺人体绑定时离家仍阻止；可在「策略与绑定」为其他房间补充人体传感器。

合成布放会避开已有图元及编辑器的标签点击区域；如果沿用本轮早期的密集演示布局，可显式加`--repair-layout`，仅重排这7个仍带原演示名称的合成实例，保持ID、设备关联和状态。它仍走FloorplanService，不改变允许家具重叠的业务规则。

1. 一级“环境与温控”：暂停→高温高湿配置（seed42）→60倍→继续。检查室温、湿度、环境光、人体、室外温度及有效性；真实时间/仿真时间独立显示。历史来自MySQL，主要解释含raw、最终合法Tset、季节来源、滞回与间隔。完整[升温开机→降温关机轨迹](docs/test-reports/evidence/t11-curve.png)来自固定时钟+真实虚拟Gateway ACK实验，不是实测房屋。
2. 一级“场景与执行”：分别执行回家、睡眠、离家，观察执行号与逐动作进度。离家有人或人体无效会拒绝；演示时在环境页明确注入有效无人读数，持续60真实秒。执行不依赖页面停留。
3. 管理员“新增场景”：名称观影模式，灯亮度20%、power=true，窗帘position=0；可加AND条件、0～3600真实秒延时或动态舒适温控引用。保存后立即执行，无需重启。编辑不改变已接受执行的快照。
4. 选择执行记录可恢复动作、参数、实际配置版本、状态、原因与命令号。“取消未发送动作”不撤销在途命令。场景温控在执行结束后继续至自身租约到期；手动、新场景或恢复自动终止旧控制器，后续温控输出不续租。
5. 只在独立测试服务上运行`python -X utf8 scripts/verify_stage5_restart.py`，验证真实SIGKILL、75秒停机、延时恢复/expired/superseded、暂停时钟/随机状态/runtime/controller保留及同号无副作用。脚本拒绝非显式测试目标。

结果见[T11报告](docs/test-reports/T11.md)、[T12报告](docs/test-reports/T12.md)、[第五阶段详细设计](docs/11-第五阶段详细设计.md)和[用户手册初稿](docs/12-用户手册初稿.md)。[T11互评](docs/reviews/T11-组员互评.md)、[T12互评](docs/reviews/T12-组员互评.md)均为“根据组员分工生成的模拟互评草稿”。

## 第四阶段完整演示（仍适用）

1. 登录后进入“空间与控制”。新安装若尚无空间，可显式“创建空白空间”；已有home不会覆盖。画房间和墙，支持20cm网格、端点捕捉；默认单灯空间如已占满房间范围，应编辑/删除原房间后再绘制新房间，删除房间保留家具。
2. 从本地类型卡拖入灯/空调/窗帘/普通家具/只读传感器，或用布放类型下拉。拖动、旋转、属性编辑后等待800ms自动保存；顶部显示状态。刷新恢复。静态属性和房间归属不含设备实时状态。
3. “物品管理”可搜索、按房间/类别取交集，新增、编辑、删除及在图中定位；图选中也高亮物品行。删除关联设备会归档并保留历史；已保存删除的撤销恢复为新图元和新设备，界面提示。
4. “类型管理”先注册加湿器设备类型：power布尔、humidity_target数值，例如20～80、步长5、默认50；再创建关联家具模板，选generic本地图。回首页布放，面板自动生成开关和滑块/输入，设55，收到真实ACK后刷新仍55。无需改通用代码。已使用能力结构不允许改，归档保留旧实例。
5. “物品管理”上传JSON→校验并预览→核对新增数量→确认提交。仅追加、同尺寸；任一错误整体拒绝。完整导出按钮下载homeai-space.json，不含实时状态/历史/凭据。现有600×500空间可先上传[合成追加样例](docs/examples/stage4-追加导入样例.json)演示成功预览和提交；同一文件重复导入会因ID冲突拒绝。向同一空间直接导回会因ID冲突拒绝；应使用独立空白同尺寸空间。冲突时“导出本地草稿”用于恢复本地几何，格式不同于可移植完整导出。
6. 控制面板点“查看历史”（首页1次点击），或一级“设备与历史”。数值来自真实ACK变化记录；布尔/枚举为事件表，空历史有说明；可按能力/上海时间/页查询。勾选“包含归档设备”可查旧设备历史。离线显示最后确认值并禁用控制，故障功能明确是虚拟演示。
7. 用两个标签编辑同一空间：一个保留草稿，另一个先保存，旧版本返回409。草稿可导出或明确选择重新加载。断网保存失败保留草稿，恢复后重试；首次读取失败不会提交空图。

## 控制与故障演示

1. 登录，等待“实时连接”；选择客厅灯，点“开关：开启/关闭”。pending显示目标和requestId，三处仍为旧确认值；执行确认后三处一致，刷新保留。
2. 设置亮度/色温。控件来自能力元数据；同能力pending期间禁用重复提交。失败后再次点击使用新requestId，自动重试沿用原号。
3. 管理员在“模拟器·故障注入”选择离线、失败、慢响应（60秒），结束后点“清除模拟故障”。离线禁用新控制；明确失败与超时分别显示。慢响应在约900ms ACK预算后timeout，迟到ACK仍可更新真实设备状态，命令仍保留timeout。
4. 网络断开时显示重连；两次WS失败后每2秒轮询，恢复快照后回到实时。命令详情独立查询，不按物理目标值猜成功。超过8秒尚无终态时改为“结果待核对”，不会无限显示发送中。
5. 刷新会查询自己的未完成请求并继续追踪原requestId，不重新提交。后端重启恢复pending/sent，状态和命令版本不重置。

## 独立测试与统一检查

测试与应用使用不同项目、网络、数据库和卷：应用homeai-stage2/homeai_app/8080，常规测试homeai-stage2-test/homeai_test/8081，空库迁移homeai-migration-test/homeai_migration_test。不能借用主机MySQL80，也不能清理用户或演示库。

```powershell
# 仅首次：生成独立测试配置，显式开启测试用模拟故障。
& 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe' -X utf8 scripts/configure.py --test
./scripts/check.ps1 -Python 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe'
# 检查会停测试项目的在线worker，避免与pytest重复运行模拟器；随后重启测试服务。
./start.ps1 -EnvFile .env.test -Python 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe'
# 检查创建了独立单灯样本，浏览器用例还需追加合成设备与绑定
docker compose --env-file .env.test exec -T backend python -m scripts.stage5_fixture
$env:E2E_ENV_FILE = '.env.test'
$env:E2E_EVIDENCE_PREFIX = 'local-' + (Get-Date -Format yyyyMMddHHmmss)
Set-Location frontend
npm.cmd ci
npm.cmd run test:e2e
Set-Location ..
```

首次验证请使用新建的专用测试项目，已有 .env.test 不覆盖。需要本机 Node 22、npm、Chrome 和 Edge。可设置 CHROME_FOR_TESTING 为受信任的独立 Chrome 可执行文件路径。统一检查拒绝非 test/*_test/*-test 目标，在隔离库上运行 Ruff、层检查、契约对比、迁移、pytest 和前端 lint/build。测试及夹具会增改合成账号、空间、场景、命令和历史，可能改变仿真和接管，不清库，不允许指向日常空间。使用自定义配置时各命令的 EnvFile、--env-file 和 E2E_ENV_FILE 须一致。

复测性能仅使用可替换的、刚导入 full 的独立合成演示项目。先备份报告文件，在 frontend 运行 `node acceptance.mjs .env.demo --synthetic-only`，写入 docs/test-reports/evidence/s8-performance.json（指定 CHROME_FOR_TESTING 时写 s8-performance-stable.json）。会临时加至 50 件、发送控制并留下历史。正常结束恢复空间，异常时检查现场再决定是否显式重导，禁止借用主库。

`python backend/scripts/check_layers.py`默认只读。后端依赖用requirements.lock完整哈希锁定，`python -m pytest`需在backend目录且已显式配置独立测试环境；未配置则拒绝连接。Compose容器内是已验收运行方式。本机后端开发需独立Python3.12环境安装锁文件，显式设置APP_ENV/APP_ORIGIN/COOKIE_SECURE/DB_HOST/DB_PORT/MYSQL_*与初始化账号变量，不猜测数据库。

前端独立入口：`cd frontend`后`npm ci`、`npm run lint`、`npm run build`、`npm run dev`。Vite开发代理默认127.0.0.1:8000，需显式启动本地后端并配置相符origin；本机双进程开发未作为本轮验收入口。

Bash统一入口为`bash ./scripts/check.sh .env.test`，可用PYTHON指定解释器。PowerShell完整成功路径已实测；Bash更新后的语法与拒绝非测试目标需以报告实际结果为准，不冒充Linux端整套再验收。

## 契约、迁移与可靠性实验

[OpenAPI](docs/contracts/openapi.json)标注 61 个 HTTP 操作已实现。契约标志只说明接口实现，真实模型分支仍待验证。[WS schema](docs/contracts/events.schema.json)包含9种事件，含场景、环境及设置更新。认证、健康和错误响应也有明确schema与示例；UUID和RFC3339格式检查显式启用。

重新生成契约（从根目录，使用当前后端镜像）：

```powershell
docker compose --env-file .env.test run --rm --no-deps --volume "D:/homeai/docs/contracts:/contracts" backend python -m scripts.export_contracts --output /contracts
```

检查模式为`--check`，不修改文件；统一检查只读挂载contracts并拒绝契约漂移。修改DTO/端点时同时更新契约、src/api消费者与测试。空间导入/导出采用独立可移植DTO，业务已由T09完成。

空库验证需新的独立目标，脚本遇到已有表会拒绝，不自动清库：

```powershell
& 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe' -X utf8 scripts/configure.py --migration-test
docker compose --env-file .env.migration.test up -d --wait mysql
docker compose --env-file .env.migration.test run --rm --no-deps --build backend python -m scripts.verify_migrations
```

本目录的迁移验证库已使用，不能再次声称为空库；原始成功证据保留。后续空库实验应新建显式配置的独立项目，保留既有数据。

真实强制重启实验只接受独立测试配置，会SIGKILL测试后端、恢复服务并检查会话/状态/命令/回执：

```powershell
& 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe' -X utf8 scripts/verify_stage3_restart.py
```

另可在相同测试环境依次执行 `scripts/verify_stage5_restart.py`、`scripts/verify_stage6_restart.py` 复测延时与授权。三个脚本都会中断测试后端并写入合成数据，勿与其他检查并发运行。

## 证据、互评与范围

- [T06报告](docs/test-reports/T06.md)、[T07报告](docs/test-reports/T07.md)、[T08报告](docs/test-reports/T08.md)、[T09报告](docs/test-reports/T09.md)：分任务实际证据；[T10报告](docs/test-reports/T10.md)含完整后端72项、四配置浏览器84项及最终展示20项复验和应用数据保留证据。
- [第四阶段详细设计](docs/10-第四阶段详细设计.md)。
- [T03报告](docs/test-reports/T03.md)：契约、空库/增量迁移、原认证保留。
- [T04报告](docs/test-reports/T04.md)：真实单灯闭环、202边界、幂等、事务、三处共享状态。
- [T05报告](docs/test-reports/T05.md)：54项完整后端检查、40项真实浏览器、真实SIGKILL与确定性崩溃窗口、数据隔离及后续复验。
- [T03互评](docs/reviews/T03-组员互评.md)、[T04互评](docs/reviews/T04-组员互评.md)、[T05互评](docs/reviews/T05-组员互评.md)均注明“根据组员分工生成的模拟互评草稿”，不冒充实际出席、发言或签字。
- [详细设计](docs/09-第三阶段详细设计.md)、[任务状态](docs/04-任务与验收清单.md)、[SQL说明](sql/README.md)、[T01](docs/test-reports/T01.md)/[T02](docs/test-reports/T02.md)历史报告。

第四阶段历史：当时保留feature/stage3工作区，未提交、推送或合并，不覆盖用户既有内容；第四阶段源指纹见[最终指纹](docs/test-reports/evidence/stage4-source.sha256)，状态/链接/敏感值检查见[交付审计](docs/test-reports/evidence/stage4-delivery-audit.json)。三人计划职责仍为李明泽架构/策略、刘宏硕后端/控制/部署、林振荣前端/可视化，模拟互评不表示三人已实际掌握代码。

## 第七阶段 · 家庭助手

登录后打开「家庭助手」或 `/assistant`。需要已有空间和设备。单灯种子可以试“打开客厅灯”。合成环境配置有空调和窗帘，可试“把客厅空调调到26度”“把空调调到17度，把窗帘开合40%”。低风险指令会自动提交，预览有效 60 真实秒。需要澄清时选择设备，需要确认时逐项核对。按命令回执和服务端状态判断结果。

默认自动模式。没有配置时明确显示关键词降级。手动选择「仅关键词」时不会调用外部服务。模型只做结构化提取，控制走同一套策略、权限、确认、虚拟设备及 MySQL 回执链。模型可接收指令、房间与设备名称、类型能力和场景名称。使用合成数据演示，避免输入隐私信息。

仅在需要启用真实模型时，为后端设置以下三个环境变量（本机可写入 Git 忽略的 .env）。不要写入前端、策略设置、日志或仓库。后端容器重建后生效，使用 `docker compose up -d --build --wait backend frontend`。保留原数据库卷和 0005 迁移。无需新增依赖。

| 环境变量 | 要求 |
|---|---|
| `NL_MODEL_URL` | OpenAI 兼容的完整 HTTPS Chat Completions 端点，包含路径，禁止 URL 用户信息、查询串和片段 |
| `NL_MODEL_KEY` | 提供方签发的 Bearer 密钥，仅填密钥本身 |
| `NL_MODEL_NAME` | 提供方的模型 ID，需支持 JSON 对象输出 |

三秒总预算，不跟随重定向，不重试。配置缺失、请求失败、超时、非法 JSON 或结构错误会降级。结构合法但目标或参数越界则直接拒绝。真实模型验证需在配置后观察“大模型解析”、结构化动作、命令成功和设备目标值回读，记录脱敏证据。当前只验证了模拟提供方和关键词链路。

专项测试使用已核对的独立 `.env.test` 和合成数据，模型变量留空。后端测试时停止该测试项目的在线 worker，详见 [T14 报告](docs/test-reports/T14.md)。测试服务启动后在 frontend 运行 `$env:E2E_EVIDENCE_PREFIX='stage7-browser'; npm.cmd run test:e2e -- assistant.spec.js`。每个账号每分钟最多 10 次新解析，短时间重复运行需要等窗口释放。浏览器测试操作合成设备并释放接管，保留确认状态和历史。

[设计](docs/14-第七阶段详细设计.md) · [使用说明](docs/12-用户手册初稿.md) · [模型与降级证据](docs/test-reports/T15.md)。

## 配置、安全与来源

密钥和连接配置只从环境读取；.env*、node_modules、缓存和数据库卷不入仓。cookie为HttpOnly/SameSite=Strict，写请求CSRF，HTTP/WS校验Origin；token不放URL、localStorage或日志。DEMO_MODE=false时故障接口拒绝，成员不能注入故障。

沿用[T00来源决策](docs/reviews/T00-技术与来源决策.md)自研SVG2D，未复制Home3D。灯示意图与页面图形原创；不分发系统字体文件。依赖用锁文件和固定基础镜像digest追踪来源。后端单worker假设是当前可靠性边界，真实硬件不在本轮范围内。
