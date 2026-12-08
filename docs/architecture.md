# 架构说明

## 一句话

后端只做三件事：鉴权、持久化、同步仲裁；前端把"读"全部落在 IndexedDB，"写"先落本地队列再异步补传。因此**断网时功能只降级为"不能审批"，浏览和填报不受影响**。

## 部署形态

```
手机浏览器 (PWA)
   │  静态资源 / SW 预缓存
   ├──────────────► FastAPI  ── SQLAlchemy ── SQLite / PostgreSQL
   │  /api/sync/*        │
   │                     └── uploads/（隐患照片，可换对象存储）
   └  IndexedDB（本地库 + 操作队列）
```

单容器部署：后端用 `StaticFiles` 直接托管 `frontend/`，不引入 Nginx 和 Node 构建链，现场一台工控机就能跑。

## 分层

| 层 | 位置 | 职责 |
| --- | --- | --- |
| 页面 | `frontend/js/views.js` | 渲染、表单、本地计算风险等级 |
| 数据访问 | `frontend/js/db.js` | IndexedDB 封装、离线队列 |
| 网络 | `frontend/js/api.js` | 仅登录、同步、审批动作 |
| 编排 | `frontend/js/app.js` | 路由、同步引擎、会话 |
| 接口 | `backend/app/routers/` | REST，薄控制器 |
| 领域 | `backend/app/models.py` | 实体、状态、约束 |
| 服务 | `backend/app/services/` | 编号生成、日期归一、审计留痕 |

## 关键设计决策

**1. 为什么前端不用框架、不做构建？**
现场部署经常没有外网、没有 Node 环境。原生 ES Module 让"改一行刷新即生效"成立，也避免了依赖投毒和长期维护成本。代价是没有组件复用，因此把公共样式抽到 `app.css`，把渲染函数按页面拆开。

**2. 为什么所有写操作都进队列，联网时也进？**
只有一条写路径才能保证"在线"和"离线"行为一致。在线时队列几乎立刻被清空，用户无感知；离线时自然堆积，恢复网络后按 `queued_at` 顺序补传。

**3. 为什么用 `client_uuid` 而不是服务端 ID 做幂等键？**
客户端在离线时无法知道服务端 ID。`client_uuid` 由客户端生成，推送时若已存在则更新而不是新建，网络抖动导致的重试不会产生重复作业票。

**4. 为什么 SOP 每次全量拉、业务数据增量拉？**
SOP 是"随时可能被查的静态知识"，体量小（几百条），全量拉保证离线可用且不会漏版本；JSA/作业票/隐患是高频写入，必须增量。

**5. 审批为什么必须在线？**
审批是责任行为，需要服务端时间戳和不可否认的审计记录。离线审批会产生时间不可信的问题，所以按钮在离线时直接不可用（记录无 `id` 时也不显示）。

## PDF 与签名

- 签名由前端 Canvas 采集，导出 PNG dataURL，服务端校验文件头与体积后落盘 `uploads/signatures/`，记录里的 `signatures` 为 `[{role, name, path, at}]`，PDF 按这个数组生成签名区。
- PDF 用 reportlab 的 `UnicodeCIDFont("STSong-Light")`，字体随阅读器替换，不需要在镜像里装字体包；表格用 platypus `Table`，A4 两列信息表 + 分块网格，打印和归档通用。
- 审批与签字绑定在同一次请求里：`POST /api/permits/{id}/action` 带 `signature_base64` 时，签名与状态变更一起提交，避免"签了没批"的中间态。

## 状态机

```
JSA:     draft ──► submitted ──► approved
                       └──────► draft（驳回）

作业票:  pending ──► approved ──► active ──► closed
            └─────► rejected

隐患:    reported ──► assigned ──► rectifying ──► pending_verify ──► closed
```

非法流转在服务端直接返回 400（见 `routers/permit.py` 的 `ALLOWED` 表），前端按钮只是入口，不作为安全边界。

## 安全边界

- 口令 PBKDF2-SHA256（12 万次迭代），token 为 HMAC-SHA256 签名，12 小时过期。
- 所有业务接口都要 Bearer token；审批类接口额外校验角色。
- 上传照片限制 8MB，按 UUID 重命名落盘，不接受客户端指定文件名。
- 生产必须开 HTTPS：Service Worker 与 `geolocation` 都要求安全上下文。

## 已知取舍

- 单实例 SQLite，不支持多写并发；多厂区请换 PostgreSQL 并加只读副本。
- 同步是"最后写入者胜"，没有做字段级冲突合并。作业票审批走服务端，因此冲突面被限制在草稿字段。
- 照片直接存本地磁盘，没有做缩略图和 CDN，量大时建议接对象存储。