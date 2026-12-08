# 数据模型

## 关系总览

```
User ──< Certificate
  │
  └──< TrainingRecord

Jsa ──< Permit          （一张 JSA 可为多张作业票提供依据）
Hazard                   （独立闭环，不强依赖 JSA）
Sop                      （知识库，无外键）
AuditLog                 （多态：entity + entity_id）
SyncOpLog                （同步幂等日志）
```

## 表设计要点

### users
四级角色：`worker`（作业人员）、`supervisor`（班组长）、`manager`（车间主任）、`admin`（安全总监/管理员）。审批权限 = `supervisor` 及以上。口令只存 PBKDF2 散列（`salt$digest`）。

### sops
`content` 存 Markdown 正文，`key_points` / `ppe` 存 JSON 数组便于手机端做要点卡片。`legal_basis` 记录编制依据（如 GB 30871-2022），`review_due` 驱动复审提醒。

### jsas
核心是 `steps` 这个 JSON 数组：

```json
{
  "seq": 1,
  "step": "拆卸法兰螺栓",
  "hazard": "扳手滑脱",
  "consequence": "手部受伤",
  "likelihood": 3,
  "severity": 2,
  "controls": "防爆扳手 + 防割手套",
  "residual": "low",
  "responsible": "张伟"
}
```

风险值 = max(likelihood × severity)，映射：≥15 重大、≥9 高、≥4 中、其余低。服务端 `compute_risk()` 与前端预览使用同一套阈值，避免"提交后等级变了"。

不拆成子表的原因：JSA 是"一次填完、整体签字"的文档，查询永远按整份取，拆表只会增加写入复杂度。

### permits
- `ptw_no` 按类型前缀 + 日期 + 序号生成：`HWP-20261208-001`（动火）、`CSP`（受限空间）、`WWP`（高处）、`EWP`（临时用电）、`LWP`（吊装）、`EXP`（动土）、`RWP`（断路）、`BLP`（盲板）。
- `checklist` 存检查项与确认人，`gas_test` 存四合一检测结果（O₂/LEL/H₂S/CO + 时间），`approvals` 存审批链（角色、姓名、结果、时间、意见）。
- 状态机见 `docs/architecture.md`，非法流转返回 400。

### hazards
`severity` 三级（一般/较大/重大），`status` 五态闭环。`photo_path` 是服务端落盘路径，`geo` 存经纬度与精度。上报时允许 `photo_base64`，服务端解码后写盘再返回路径，这样离线拍的照片也能随队列一起补传。

### certificates / training_records
证书只存台账（名称、编号、发证机关、有效期），到期提醒由 `expires_on - today` 实时计算，不依赖定时任务。培训记录用于培训矩阵统计，后续可扩展"岗位必修课程"。

### audit_logs
审批、关闭、状态变更都写一条，含操作人、时间、payload。检查时按 `entity + entity_id` 拉时间线。

### sync_op_logs
`client_uuid` 唯一。同一操作重推时只更新日志，不重复建单——这是离线补传可靠性的兜底。

## 扩展建议

| 需求 | 改法 |
| --- | --- |
| 多厂区/多租户 | 所有业务表加 `site_id`，鉴权时注入，查询统一过滤 |
| 作业票电子签名 | `permits` 加 `signatures` JSON（角色 → 签名图路径 + hash） |
| 承包商管理 | 新增 `Contractor` + `contractor_id` 外键，证书挂到承包商人员 |
| 风险库沉淀 | 新建 `RiskLibrary`，JSA 步骤可从库中引用，减少重复填写 |
| 检查表模板化 | 把 `PTW_CHECKLIST` 移到数据库，按企业实际票面维护 |