# 农田托管调度台

农技员编排托管田块、分配农机与作业时序，各方签收农事后按统一作业计划执行。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 田块登记 | `field` | 田块 | 田块编号、面积亩、土壤类型 |
| 农时编排 | `season` | 农时 | 农时名称、起止日期、作物类型 |
| 农机调度 | `machine` | 农机 | 农机编号、农机类型、驾驶员 |
| 作业通知 | `task` | 作业单 | 作业日期、作业类型、田块编号 |
| 耕耘记录 | `tillage` | 耕耘记录 | 作业日期、耕地深度、旋耕次数 |
| 播种记录 | `seed` | 播种记录 | 播种日期、种子品种、播种量斤 |
| 灌溉安排 | `irrigate` | 灌溉安排 | 灌溉日期、灌溉方式、水量方 |
| 施肥记录 | `fertilize` | 施肥记录 | 施肥日期、肥料种类、用量公斤 |
| 植保记录 | `pesticide` | 植保记录 | 施药日期、药剂名称、用量毫升 |
| 收获安排 | `harvest` | 收获安排 | 收获日期、预计产量、收割方式 |
| 烘干批次 | `drying` | 烘干批次 | 批次编号、进粮日期、水分率 |
| 仓储记录 | `storage` | 仓储记录 | 入库日期、仓号柜号、入库重量 |
| 品质检测 | `quality` | 品质检测 | 检测日期、样本编号、检测项目 |
| 变更签收 | `change` | 变更单 | 变更事项、影响田块、生效日期 |
| 田管进度 | `progress` | 田管进度 | 田块编号、当前阶段、完成率 |
| 农事笔记 | `note` | 农事笔记 | 记录日期、田块编号、观察内容 |
| 农技交接 | `handover` | 交接单 | 交出人员、接班农技、遗留事项 |
| 季末计划 | `seasonplan` | 季末计划 | 季度名称、耕种方案、植保方案 |
| 产量记录 | `cropyield` | 产量记录 | 田块编号、实收产量、亩产公斤 |
| 测土配方 | `soil` | 测土配方 | 采样日期、氮含量、磷含量 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 灌溉水源匹配与开闸工作台（QT-7 / QT-70 东渠冲突）

田块登记页每行都有「水源匹配」按钮，按**实际选中行的田块 id** 调用
`GET /api/business/field-water/{field_id}`；后端用
`app/services/field_link.py::record_belongs_to_field` 做精确田块归属判定
（显式`田块编号`优先，单号按编号边界匹配，`QT-7` 不会命中 `QT-70`）。
灌溉工作台（前端路由 `/water-workbench`，导航「灌溉工作台」）的核验单开闸校验
复用同一份判定，两处不再各写一套包含逻辑。

种子场景：QT-7（id=4）持原排班东渠放水联 `FL-DQ-QT-7-1212` 与核验单
`YHZ-QT-7-1212`，已领联未开闸；QT-70（id=5）持最新改派申请
`GAIN-QT-70-1212` 与待生效核验单 `YHZ-QT-70-1212`，两田共用东渠
`SLOT-DQ-20261212-0800`（2026-12-12 08:00–09:00）一个时段。

工作台接口（`app/routers/water.py`，业务在 `app/services/water.py`）：

| 接口 | 作用 |
| --- | --- |
| `GET /api/business/water/state` | 时段、放水联、改派申请、核验单、开闸确认台账 |
| `POST /api/business/water/gate-open` | 凭核验单确认实际开闸；同时段唯一授权，并发仅一次生效；同 `idempotency_key` 或同核验单重复提交返回同一次确认 |
| `POST /api/business/water/coupons/{code}/return` | 现场核实未开闸并交回原联，优先级切换给改派田、原核验单作废 |
| `POST /api/business/water/applications/{code}/retain` | 原联继续给原田放水，改派申请保留 |
| `POST /api/business/water/reset` | 把演练场景恢复为初始局面 |

不变量：原联一旦真实放水，原田、开闸时刻、实放水量在确认台账中冻结，
交回/改派接口会拒绝变更；开闸结果原子回写田块记录的`水源待办`
（多模块 SQLite 事务 + 进程锁，跨进程并发由 `BEGIN IMMEDIATE` 串行化）。
