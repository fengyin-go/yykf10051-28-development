# 路面检测协作台

检测员协同记录路面裂缝、坑槽和车辙检测数据，分段评定路况等级并核对养护建议。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              25个业务模块配置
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
| 路段划分 | `segment` | 路段 | 路段编号、起点桩号、终点桩号 |
| 裂缝记录 | `crack` | 裂缝 | 裂缝编号、裂缝类型、裂缝长度 |
| 坑槽标记 | `pothole` | 坑槽 | 坑槽编号、坑槽面积、坑槽深度 |
| 车辙测量 | `rut` | 车辙 | 车辙编号、车辙深度、车辙宽度 |
| 路况评级 | `grade` | 路况评级 | 评级编号、路段编号、评定等级 |
| 养护方案 | `repair` | 养护方案 | 方案编号、病害类型、处置措施 |
| 纹理检测 | `texture` | 纹理 | 纹理编号、构造深度、摩擦系数 |
| 弯沉检测 | `deflection` | 弯沉 | 弯沉编号、弯沉数值、加载轴重 |
| 芯样采集 | `core` | 芯样 | 芯样编号、采集位置、芯样直径 |
| 标线评估 | `marking` | 标线 | 标线编号、标线类型、逆反射值 |
| 排水设施 | `drainage` | 排水设施 | 设施编号、设施类型、堵塞程度 |
| 材料取样 | `material` | 材料取样 | 取样编号、材料类型、取样日期 |
| 接缝检查 | `joint` | 接缝 | 接缝编号、接缝类型、嵌缝料状态 |
| 日常巡查 | `patrol` | 巡查 | 巡查编号、巡查路线、巡查日期 |
| 抗滑检测 | `skid` | 抗滑检测 | 检测编号、摆式摩擦值、检测速度 |
| 平整度测量 | `roughness` | 平整度 | 测量编号、IRI值、测量长度 |
| 桥面检测 | `bridge` | 桥面 | 桥面编号、桥面铺装、伸缩缝状态 |
| 气候记录 | `climate` | 气候 | 记录日期、气温读数、降水量值 |
| 完工验收 | `accept` | 完工验收 | 验收编号、养护方案、验收日期 |
| 费用台账 | `budget` | 费用台账 | 台账编号、费用类别、发生金额、施工段 |
| 费用授权范围单 | `authscope` | 授权范围单 | 授权单号、经办人、施工段、授权金额 |
| 岗位可办范围 | `position` | 岗位范围 | 岗位、操作人、可办施工段 |
| 交班批次 | `handover` | 交班批次 | 批次编号、交出人、接收人、台账列表 |
| 养护方案结算台账 | `settlement` | 结算台账 | 结算编号、关联方案、施工段、凭据类型、签字人 |
| 方案合并记录 | `merger` | 合并记录 | 合并单号、原方案、合并后方案、授权边界 |

## 费用核销规则

- 核销只认施工段授权：费用台账的 `施工段` 必须与 `authscope` 里经办人的有效授权一致，
  `position` 里登记了岗位可办范围的，范围外的施工段一律拒绝。
- 核销金额不能超过授权余额；不能把越界支出部分或全部标成已核销。
- 尚未支付时可发起交班批次，接收人必须对批次内每个施工段各有独立有效授权才能签收。
- 养护方案合并（K5 南北合并）只改支出归属的方案号，不扩大任何经办人的施工段授权；
  已生效的核销仍按原授权单回查。
- 同一笔付款后续的支出调整，只能由当前实际续办责任人签署，需持有该施工段的独立授权；
  原核销凭据保留，调整另开凭据，两者都落到 `settlement`。
- 回查接口：`GET /api/{module}/{id}/trace`，串联授权范围单、交班记录、核销/调整凭据和结算台账。

动作接口支持带办理上下文：

```json
{
  "action": "核销签发",
  "operator": "乙",
  "position": "夜班财务",
  "amount": 120,
  "section": "北段",
  "authorization": "AUTH-N-002",
  "batch": "BATCH-K5-01",
  "target_plan": "K5-合并",
  "source_plans": ["K5-北", "K5-南"]
}
```

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
