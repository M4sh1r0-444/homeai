# 数据库迁移与单灯种子

正式验收使用 MySQL 8.0.44。唯一建表入口为 `backend/app/data/migrations/versions/` 的Alembic版本，通过 `python -m scripts.migrate` 执行upgrade head；重复运行不删除、不重建已有表。0001_auth为认证；0002_home执行同目录冻结SQL，不从未来ORM动态生成旧迁移。

当前共27张表（含alembic版本）：认证、类别/类型/能力、空间文档/房间/家具投影、设备确认状态、命令/尝试事件/状态历史、接管/fence、虚拟硬件状态/唯一回执、导入预览、场景/执行/计划/决策，以及环境历史与运行文档。0003_catalog.py/.json只补缺失类型；0004_import.py增加import_tokens；0005_environment.py/.json增量增加env_readings和automation_documents，不重建旧表。

T11/T12已实现环境/温控和场景业务。automation_documents按命名空间持久化simulator/settings/bindings/thermal-runtime/controller/group/command-authority及接受序号，数据层只保存，不解释策略。环境历史有房间外键和房间/指标/真实时刻索引；既有scheduled_actions使用status/due_at索引。执行快照与定义分开，软归档场景保留历史外键；接受、接管、fence与持久计划同事务。ACK运行态与确认设备/命令结果同事务，提交后才广播。

空间唯一写边界为FloorplanService：JSON、投影、房间归属、自动设备创建/归档同事务，按home行锁比较版本。删除的投影/房间行保留为历史引用墓碑，活动投影由当前文档ID集合确定；已删除物品ID不能复用。设备状态不进入空间文档。管理类型与空间保存共用空间锁，防止引用竞争。

import_tokens只保存token哈希、用户、规范化payload/hash、原版本、5真实分钟期限和已消费请求结果。预览不写空间/类型/设备业务行，提交连同新类别/类型/模板在同事务内保存与消费。幂等结果保留，不因过期重放产生第二次导入。

账号初始化只插入不存在的账号，不覆盖原有口令、角色或会话。单灯种子必须另行显式运行`python -m scripts.seed_single_light`：只允许APP_ENV=test或DEMO_MODE=true的非生产环境，已有home空间直接保留，不重置任何表。只有FloorplanService同事务写初始文档、投影、设备和物理初值，启动/测试/迁移不自动重置演示数据。full/blank重置仍未实现。

`devices`是应用确认状态；`virtual_device_states`和`gateway_receipts`是持久虚拟硬件执行记录。它们分开以验证“物理已执行但应用尚未收到ACK/尚未回写”的崩溃窗口。状态/历史/命令结果同事务，提交后再广播。requestId全局唯一且MVP不清理，重复请求不再次执行。

空库验证使用独立homeai_migration_test。脚本`python -m scripts.verify_migrations`拒绝已有表的目标库，不通过清库来伪造空库成功。T03的空库→认证→增量业务迁移、原数据指纹/会话及重复种子证据见[报告](../docs/test-reports/T03.md)。

项目库由 Compose 的 MYSQL_DATABASE/MYSQL_USER/MYSQL_PASSWORD 显式建立；不访问主机 MySQL80。测试使用独立 Compose 项目和 *_test 库，不提供 truncate/drop/reset 入口。MySQL 首次初始化后改变 .env 中的口令不会自动更新卷内账号；需保留原配置，凭据轮换另行操作。

T13 继续使用 0005。automation_documents 的 e1-runtime 按房间保存无人起点和除湿需求，binding-invalid 标记需要重新确认的房间，decision-signature 区分环境和场景控制器。已有 device_leases 和 device_fences 跨进程保留接管时间及能力授权序号。绑定、关联失效、运行状态和授权在同一事务更新，不改建表脚本，无新增连接参数。

## 第七阶段助手存储

继续使用 0005 的 automation_documents，无新表或重置。nl-preview: 后接 parseId 摘要，保存用户、指令指纹、结构化意图、动作快照、确认摘要、解析方式、原因、期限及消费状态。nl-request: 后接请求号摘要，保存请求签名和响应索引。nl-rate: 按用户记录最近解析时间。nl-exec: 关联本人命令或场景执行。预览过期不再可执行，历史记录沿用现有留存策略。外部模型连接信息和原文不写 settings 或上述文档。
