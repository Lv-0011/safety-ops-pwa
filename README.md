# 安全作业通 SafetyOps

> 面向班组和施工现场的轻量安全生产管理 PWA：SOP 库、作业前 JSA、作业票流程、隐患随手拍、培训证书到期提醒，**断网也能用**。

不用上架应用商店，手机浏览器打开即用，可添加到桌面当作 App；一个容器 + 一个 SQLite 文件就能私有化部署。

> **免责声明**：本项目是通用的安全生产管理**工具**，不是安全评价、安全咨询或合规认证服务。软件不构成对企业安全生产条件、管理制度或作业方案的任何判断，也不替代使用方依法应建立的安全生产管理体系。使用者应自行确保其使用方式符合《安全生产法》及所在地法规、标准的要求，并对本企业的人员、作业与数据承担全部管理责任。详见下方「免责声明与使用边界」。

| 首页 | SOP 库 | 作业票详情 |
| --- | --- | --- |
| ![首页](docs/screenshots/home.png) | ![SOP](docs/screenshots/sop-list.png) | ![作业票](docs/screenshots/permit-detail.png) |

| 隐患随手拍 | 人员管理 |
| --- | --- |
| ![隐患](docs/screenshots/hazard-list.png) | ![人员](docs/screenshots/people-list.png) |

### 现场签字权限（v0.5.0）

签字身份由**后端判定**，前端传什么都无效：

- **作业人员（worker）账号不显示、也不能使用签字功能**（前端隐藏入口，后端直接 403）
- 作业票：申请人→「作业负责人」；票面监护人→「监护人」；班组长/车间主任/安全总监→对应职务
- JSA：编制人→「作业负责人」；班组长及以上→对应职务
- 其他人点签字按钮直接 403；同一身份重复签返回 400

## 为什么做这个

市面上的安全生产系统要么是重部署的 Java 后台（PC 端、必须联网），要么是 Excel 台账。现场真正卡住的地方是：**罐区没信号、手机不方便装 App、检查时要立刻调出 SOP 原文、动火票催了三遍还没签**。

所以这个项目的三个硬约束：

1. **离线优先**：SOP 全量缓存在本机，JSA、作业票、隐患可以先离线填写，联网自动补传。
2. **手机优先**：单页 PWA，一屏一屏地走流程，不用培训也会用。
3. **合规留痕**：审批链、气体检测、整改闭环、审计日志都落库，检查时能导出打印。

## 功能

| 模块 | 已实现 | 说明 |
| --- | --- | --- |
| SOP 库 | ✅ | 分类、全文搜索、关键控制点、劳保用品、法规依据、复审日期；全量离线可查 |
| 作业前 JSA | ✅ | 作业步骤拆分、危害/后果、L×S 打分、控制措施、主管签批 |
| 作业票 | ✅ | 动火、受限空间、高处、临时用电、吊装、动土、断路、盲板抽堵；作业内容/区域/监护人/时长四项必填校验（前后端双重）；检查项、气体检测、审批链、状态机、打印 |
| 隐患随手拍 | ✅ | 拍照（前端压缩）、定位、分级、指派、整改说明、闭环 |
| 培训与证书 | ✅ | 证书记录、60/30 天到期提醒、培训记录 |
| 离线同步 | ✅ | IndexedDB + 操作队列 + 幂等推送 + 增量拉取 |
| 人员管理 | ✅ | 管理员/车间主任增改账号、重置密码、停用、录入证书与培训记录；管理员才能授予管理员 |
| 权限 | ✅ | 作业人员 / 班组长 / 车间主任 / 管理员四级 |
| 手写签名 | ✅ | Canvas 签名落 PNG，绑定签字人/时间，钉在票面与 PDF 签名区 |
| 导出 PDF | ✅ | 服务端 reportlab 生成 A4 票面（作业票 / JSA），可直接归档或发甲方 |
| 小程序端 | ⚠️ | 架构已按 API 复用设计，尚未实现，见路线图 |

## 快速开始

### 本地运行（Python 3.11+）

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

打开 <http://127.0.0.1:8000>。首次启动会建库；v0.7.0 起**默认不再灌演示数据**，需要体验时用 `SAFETY_SEED_DEMO=1` 启动一次。

演示账号（仅 `SAFETY_SEED_DEMO=1` 时存在）：

| 账号 | 密码 | 角色 |
| --- | --- | --- |
| admin | admin123 | 管理员 / 安全总监 |
| manager | 123456 | 车间主任（可审批） |
| supervisor | 123456 | 班组长（可审批） |
| worker | 123456 | 作业人员 |

### 忘记密码怎么办

普通账号忘了密码：找管理员在「设置 → 人员管理」里点该成员，重置密码即可。

**管理员自己也忘了**（没人能帮他重置）：到跑服务的那台机器上，用命令行直接改库，不需要登录网页：

```bash
cd backend
python -m app.cli list-users             # 先看有哪些账号
python -m app.cli reset-password admin   # 自动生成一个随机临时密码并打印出来
```

指定密码也行：`python -m app.cli reset-password admin 新密码`（至少 6 位）。改完用新密码登录，进去后到「设置 → 账号安全」改成自己的密码。

Jetson Nano / systemd 部署时（代码在 `/opt/safetyops`）：

```bash
cd /opt/safetyops/backend && /opt/safetyops/venv/bin/python -m app.cli reset-password admin
```

Docker 部署时：

```bash
docker compose exec app python -m app.cli reset-password admin
```

> 部署到生产环境前必须修改默认密码和 `SAFETY_SECRET_KEY`。

### 手机访问（局域网）

> v0.7.0 起手机端建议走 HTTPS：Service Worker 离线缓存、拍照、定位都要求安全上下文，`http://局域网IP` 只能用在线功能。下面给了两种免费做法。

1. 电脑和手机连**同一个 Wi-Fi**，手机先关掉移动数据
2. 双击 `手机访问.bat`（或 `ipconfig` 查 IPv4），拿到形如 `192.168.1.154` 的地址
3. 手机浏览器打开 `http://电脑IP:8080`，注意是 **http**，不要加 s
4. 想更省事：电脑上访问 `http://127.0.0.1:8080` 正常后，把地址生成二维码给手机扫

打不开的排查顺序：电脑本机 `127.0.0.1:8080` 能不能开 → 电脑上用 `http://电脑IP:8080` 能不能开 → 手机 ping 不通就是 Wi-Fi 隔离（公共/校园 Wi-Fi 常见），改用手机热点或内网穿透。

### 局域网 HTTPS（推荐，10 分钟）

Service Worker、相机、定位在 `http://192.168.x.x` 下会被浏览器禁用，现场离线就失效了。三种做法，按条件选：

1. **有域名**：用 Caddy 反代，自动签 Let's Encrypt 证书。

```caddy
safety.example.com {
    reverse_proxy 127.0.0.1:8080
}
```

2. **只有内网**：`mkcert` 自签证书 + Caddy/Nginx，然后把根证书装到每台手机上（设置 → 安全 → 安装证书）。

```bash
mkcert -install && mkcert 192.168.1.229
```

3. **不想配证书**：用 Cloudflare Tunnel 之类把内网端口映射到一个 https 域名，手机直接开那个地址。

验证是否生效：手机浏览器地址栏出现锁图标，Chrome 里「应用 → 安全上下文」显示 `Secure`；《设置 → 数据与同步》能看到「离线可用」。

### Docker

```bash
docker compose up -d --build
```

容器内以非 root 用户（uid 10001）运行，`data/` 需要可写。

数据落在 `./data`（SQLite + 上传的隐患照片）。

### 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `SAFETY_SECRET_KEY` | `dev-only-change-me` | token 签名密钥，生产必须改成 32 位以上随机串，否则启动时日志会告警 |
| `SAFETY_DB_URL` | `sqlite:///backend/data/safety.db` | 可换 PostgreSQL：`postgresql+psycopg://...` |
| `SAFETY_UPLOAD_DIR` | `backend/data/uploads` | 照片存储目录，可挂 NFS/对象存储 |
| `SAFETY_TOKEN_TTL` | `43200` | 登录有效期（秒） |
| `SAFETY_SEED_DEMO` | `0` | 是否写入演示数据（含 demo 账号）；生产保持 0 |
| `SAFETY_ALLOW_RESET_DEMO` | `0` | 是否允许「清空演示数据」接口，生产保持 0 |
| `SAFETY_LOGIN_MAX_FAILS` | `5` | 同一账号+IP 连续密码错误多少次后锁定 |
| `SAFETY_LOGIN_LOCK_SECONDS` | `600` | 锁定多长时间（秒） |
| `SAFETY_CORS_ORIGINS` | 空 | 允许跨域的前端来源，逗号分隔；为空表示只允许同源 |
| `SAFETY_SYNC_PAGE_SIZE` | `500` | 增量同步每页条数 |

## 目录结构

```
safety-ops-pwa/
├── backend/
│   ├── app/
│   │   ├── main.py            # 应用装配、静态托管
│   │   ├── models.py          # 领域模型（SOP/JSA/Permit/Hazard/Certificate…）
│   │   ├── schemas.py         # 请求体校验
│   │   ├── auth.py            # PBKDF2 + HMAC token
│   │   ├── seed.py            # 演示数据
│   │   ├── routers/           # auth/sop/jsa/permit/hazard/training/sync/dashboard
│   │   └── services/          # 编号、序列化、日期转换、审计
│   └── requirements.txt
├── frontend/                  # 纯静态 PWA，由后端直接托管
│   ├── index.html
│   ├── manifest.webmanifest
│   ├── sw.js                  # 预缓存 + 导航回退 + 静态资源 SWR
│   ├── css/app.css
│   └── js/{app,views,api,db}.js
├── docs/                      # 架构、数据模型、离线同步、路线图
└── docker-compose.yml
```

## 技术选型

- **后端**：FastAPI + SQLAlchemy 2.0，SQLite 默认（单文件备份，适合单厂区），可切 PostgreSQL。
- **前端**：原生 ES Module，无构建步骤——改完刷新就能看，不需要 node_modules，方便现场调试和二次开发。
- **离线**：IndexedDB（Dexie 轻封装手写版）+ Service Worker 预缓存 + 幂等同步队列。
- **鉴权**：PBKDF2 口令散列 + HMAC 签名 token，不引 JWT 库，减少依赖面。
- **PDF**：reportlab + CID 字体 `STSong-Light`，不依赖系统字体包，`python:slim` 镜像直接出中文。

## API

启动后访问 `/docs` 有完整 OpenAPI 文档。核心接口：

```
POST /api/auth/login              登录换取 token
GET  /api/sync/pull?since=...     全量/增量拉取
POST /api/sync/push               提交离线操作队列（按 client_uuid 幂等，服务端二次校验字段与权限）
GET  /uploads/{path}?t=token      签名图/照片（需登录，不带 token 返回 401）
GET  /api/sops                     SOP 列表（支持 q / category）
PATCH /api/sops/{id}               修改规程（改正文前自动留历史版本）
GET  /api/sops/{id}/versions       规程历史版本
POST /api/jsa                     新建 JSA
POST /api/jsa/{id}/approve        签批
POST /api/jsa/{id}/sign           现场签字
GET  /api/jsa/{id}/pdf            JSA 报告 PDF
POST /api/permits                 申请作业票
POST /api/permits/{id}/action     approve / reject / activate / close（可带签字）
POST /api/permits/{id}/sign       作业负责人 / 监护人现场签字
GET  /api/permits/{id}/pdf        服务端生成 A4 作业票 PDF
POST /api/hazards                 隐患上报（支持 base64 照片）
POST /api/hazards/{id}/close      整改闭环
GET  /api/training/certificates?expiring=60
GET  /api/users                   人员列表（含停用、证书数；班组长及以上）
POST /api/users                   新增人员账号（管理员才能建管理员）
PATCH /api/users/{id}             改姓名/部门/电话/角色/启用停用
POST /api/users/{id}/reset-password  重置密码
POST /api/users/{id}/certificates 录入证书（自动算剩余天数）
POST /api/users/{id}/training     录入培训记录
```

## 部署注意

- v0.7.0 起登录连续失败 5 次锁定 10 分钟；改密码后其它设备上的旧登录立即失效。
- 数据库仍是 `create_all` 建表（新增表会自动建），改动既有字段需要自己写 `ALTER TABLE`；后续版本会引入 Alembic。
- 时间戳目前是服务器本地时间（naive），跨时区部署需自行统一时区。
- 生产使用 HTTPS（Service Worker 与定位都要求安全上下文；localhost 例外）。
- SQLite 适合单实例；多实例部署请换 PostgreSQL，并把 `UPLOAD_DIR` 换成共享存储。
- 演示数据仅用于体验，正式上线前清空 `data/` 并重置账号。

## 免责声明与使用边界

**性质**：本软件是记录与流转工具，作用是把纸质台账电子化，不改变任何责任主体。作业票该谁批、SOP 该怎么写、隐患该多久整改，仍由使用单位的安全生产责任制决定。

**不构成**：

- 安全评价、安全设施设计、安全生产标准化咨询等需要相应资质的服务；
- 对 GB 30871 等标准的"符合性认证"。项目中的模板仅**参考**相关标准整理，是否适用、是否满足最新版本，需由使用单位的安全管理人员核对确认；
- 对数据的准确性、完整性、可恢复性的担保。请自行做好备份（`data/` 目录 + 上传目录）。

**默认无担保**：软件按"现状"提供，不提供任何明示或默示的担保，包括适销性、特定用途适用性与不侵权担保。因使用或无法使用本软件造成的任何直接或间接损失，作者与贡献者不承担责任。完整条款见 [LICENSE](LICENSE)（Apache-2.0 第 7、8 条）。

**使用方需自行落实**：

1. 上线前修改默认账号密码与 `SAFETY_SECRET_KEY`；
2. 生产环境启用 HTTPS，并限制数据库与上传目录的访问权限；
3. 涉及员工姓名、证件、照片等个人信息时，按《个人信息保护法》取得授权并最小化收集；
4. 定期导出备份，关键审批保留可追溯的书面或电子留痕。

**关于二次开发**：修改、分发或商用均允许（Apache-2.0），但请保留本文件与 LICENSE，并且不要以"官方认证""符合国标"等表述对外宣传，以免把工具变成对第三方的承诺。

## 许可

Apache-2.0，可商用、可私有化改造。详见 [LICENSE](LICENSE)。

### v0.5.0 新增

- 人员详情可编辑姓名、部门、电话、角色（账号不可改，密码走「重置密码」）
- 证书续期可选起始日（从哪天开始算），自动预览续后到期日
- 证书台账：点卡片进入编辑，支持「续 1 年 / 续 3 年」快捷续期、改到期日、删除；列表显示有效期进度条与「有效 / 临期 / 过期」统计
- 设置页新增「操作记录」，全员可查：作业票、JSA、隐患、人员、证书、培训、登录留痕（最近 200 条，可按类型筛选）

### v0.6.0 新增

- SOP 库搜索框右侧「+」按钮：班组长及以上可直接新建规程
- 规程支持正文配图（上传后自动插入 `![](/uploads/sops/xxx.jpg)`，详情页渲染成图并带图注）
- 已有规程可编辑：详情页右上「编辑规程」，改编号/名称/类别/版本/依据/复审日期/正文/控制点/劳保用品
- 新建与编辑写操作记录（`/api/audit?entity=sop`）

### v0.6.1 新增

- 管理员可一键清空演示数据：`POST /api/admin/reset-demo`（安全总监权限）
  - 清空作业票、JSA、隐患、证书、培训、操作记录与同步日志
  - 人员只保留一个管理员，姓名统一为 `admin`，其余账号全部删除
  - SOP 库不受影响
  - 返回 `reset_token`，客户端下次同步会自动清空本地缓存并全量重拉，手机上不会残留旧数据

### v0.6.2 变更

- 登录页不再显示演示账号快捷填入（清库后那些账号已不存在，避免误导）；账号统一由管理员在「设置 → 人员管理」开通
- 演示账号仅在新装且启用 `SAFETY_SEED_DEMO=1` 时由种子数据创建

## v0.6.3 修复

- 修复「人员管理 → 新增人员」页面报 `v.renderPersonNew is not a function`（v0.5.0 重构人员页时该函数被误删）。已恢复新建人员表单，并改为纯 JS 校验：姓名/账号必填，账号限字母数字下划线 3–32 位，密码至少 6 位，手机号 11 位。
- 新增自动化回归测试 `test_frontend_routes_have_exports`：扫描 `app.js` 里所有 `v.renderXxx` 调用，校验 `views.js` 中确实存在同名导出，避免再次误删页面函数。

## v0.6.4 新增

- 「设置 → 账号安全」支持本人修改密码：需输入原密码，新密码至少 6 位且两次一致，改完立即生效并写入操作记录（接口 `POST /api/auth/password`）。
- 新增服务器端命令行工具 `python -m app.cli`，解决「管理员忘了密码、没人能重置」的死锁：
  - `list-users` 列出账号，`reset-password <账号> [新密码]` 重置（不填密码则生成随机临时密码），`whoami` 查看当前数据库
  - 直接操作 SQLite，不依赖网页登录，Docker / systemd 部署同样可用
- 登录页脚提示与 README 增加「忘记密码怎么办」说明。

## v0.7.0 安全加固

这一版按一次外部审计（含实际跑通的攻击脚本）逐条修，重点不是加功能，是把「能悄悄改」「能绕过审批」「能白看」这三类洞堵上。

### 严重问题

- **已批准的记录不能再改**：作业票进入 `approved / active / closed / rejected` 后，任何更新（包括走 `/api/sync/push`）返回 409；JSA 进入 `approved` 后同样锁定。作业人员只能改自己提交的单据。
- **审批不能被绕过**：JSA 的风险等级一律由服务端按步骤重新计算（前端传的 `risk_level` 直接忽略），状态只接受 `draft / submitted`，`approved` 只能走 `/api/jsa/{id}/approve`；作业票加了四眼原则——申请人不能审批自己的票。
- **同步接口与正常接口同一套校验**：`/api/sync/push` 的每条 payload 先过 Pydantic 模型，字段不合法返回 `字段 不合法：原因`，不再直写库。
- **上传文件要登录**：`/uploads/...` 从静态目录改成受保护路由，必须带 `Authorization: Bearer` 或 `?t=<token>`，未授权 401；同时做了路径穿越校验（`resolve()` + `relative_to`）。
- **登录防爆破**：同一账号+IP 连续 5 次密码错误锁定 10 分钟（返回 429），成功登录清零。
- **改密码即踢下线**：token 里带口令指纹 `pwv`，改密码后其它设备上的旧 token 立刻 401；改密码的响应直接返回新 token，自己不会被踢。
- **口令散列升级**：`pbkdf2_sha256$210000$salt$digest`，盐改用 `secrets.token_hex(16)`；旧格式（12 万次迭代）仍可登录，下次改密码自动升级。
- **默认密钥告警**：`SAFETY_SECRET_KEY` 还是 `dev-only-change-me` 时启动日志打 WARNING。
- **演示数据默认关闭**：`SAFETY_SEED_DEMO` 默认 0，不会再在正式库里塞 `admin/admin123`。

### 越权与数据暴露

- 同步拉取的 `people` 里，手机号只对本人和车间主任及以上可见，其他人拿到的是 `null`。
- 「清空演示数据」接口要 `SAFETY_ALLOW_RESET_DEMO=1` 且请求体带 `{"confirm":"RESET"}`，防止生产误触清库。
- 换人登录或退出时清空 IndexedDB、离线队列和同步游标，上一个人的待上传操作不会挂到下一个账号名下。

### 同步与离线

- 拉取分页：每类每次 500 条，返回 `truncated` 与 `next_since`，前端循环翻页，不再静默丢数据。
- 删除会下发：新增 `deleted: [{entity, id}]`，证书删除后客户端同步删除本地副本。
- 推送失败重试 5 次后出队并提示「内容仍保存在本机」，不再无限重试卡死队列。
- Service Worker 修了 `res.clone()` 时序导致的 `body already used`；`/uploads/` 走网络不缓存；新增「有新版本，立即更新」提示条。

### 现场可用性

- 签名板改用 Pointer Events，支持手写笔/触控笔，不再只认鼠标。
- 字号整体上调（说明文字 12.5–13px，次要按钮 38px，底部导航最小 52px），戴手套也好点。
- 「重置密码」等输入从浏览器 `prompt()` 换成站内弹窗。
- 补齐若干 `aria-label` / `aria-live`，错误提示会被读屏播报。

### 工程

- 依赖写明最低版本和上限（FastAPI ≥0.115.6、SQLAlchemy ≥2.0.36、Pydantic ≥2.10.4、reportlab ≥4.2.5、<6）。不锁死小版本是因为 Python 3.14 上部分 pydantic-core 版本没有预编译轮子，锁死会装不上；实际在 Python 3.12 和 3.14 上各跑过一遍完整测试。
- 容器改为非 root 运行（uid 10001）。
- CORS 默认关闭（同源），需要跨域时用 `SAFETY_CORS_ORIGINS` 白名单。
- 增加安全响应头：`X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`、`Permissions-Policy`、CSP。
- 隐患照片改走与 SOP 图同一套校验（文件头 + 大小 + 空文件），删掉第二份弱实现。
- 票号取「当天最大序号 +1」，并发建票撞号会重试，不再按 count 生成。
- SOP 正文/标题每次修改前自动留一个历史版本，详情页可查（`GET /api/sops/{id}/versions`）。
- 测试从 24 个增加到 33 个，覆盖上面每条关键约束（篡改已批准单据、越权拉手机号、旧 token、上传鉴权、同步校验、爆破锁定、清库确认等）。

### 还没做

数据库迁移（仍 `create_all`）、时间戳统一 UTC、SOP 版本对比（只存快照不做 diff）、CI 里加依赖漏洞扫描。这些在路线图里。
