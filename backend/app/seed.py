"""演示数据：一套能跑通闭环的最小数据集。生产部署时设 SAFETY_SEED_DEMO=0。"""
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import hash_password
from .models import Certificate, Hazard, Jsa, Permit, Sop, TrainingRecord, User


def seed_all(db: Session) -> None:
    if db.scalar(select(User).limit(1)):
        return

    today = date.today()

    users = [
        User(username="admin", name="王建国", role="admin", department="安环部",
             phone="13800000001", password_hash=hash_password("admin123")),
        User(username="manager", name="李海涛", role="manager", department="生产部",
             phone="13800000002", password_hash=hash_password("123456")),
        User(username="supervisor", name="赵磊", role="supervisor", department="一车间",
             phone="13800000003", password_hash=hash_password("123456")),
        User(username="worker", name="张伟", role="worker", department="一车间",
             phone="13800000004", password_hash=hash_password("123456")),
    ]
    db.add_all(users)
    db.flush()
    zhang, zhao, li = users[3], users[2], users[1]

    sops = [
        Sop(
            code="SOP-HW-001", title="动火作业安全操作规程", category="动火作业", version="v3.1",
            scope="厂区内电焊、气割、打磨等产生明火或火花的作业",
            legal_basis="GB 30871-2022 危险化学品企业特殊作业安全规范",
            owner="安环部", review_due=today + timedelta(days=200),
            key_points=[
                "动火前必须办理动火作业票，一级动火由安全总监审批",
                "作业点 15m 内清除可燃物，无法清除的采取接火盆或防火毯隔离",
                "动火前 30 分钟内做可燃气体分析，LEL 必须小于 0.5%",
                "必须设专职监火人，作业期间不得离岗",
                "作业结束 30 分钟内复查现场，确认无阴燃",
            ],
            ppe=["焊接面罩", "阻燃服", "绝缘手套", "安全鞋", "防尘口罩"],
            content="""## 一、作业前

1. 确认动火级别，办理对应级别动火作业票，票证齐全方可作业。
2. 检查动火设备：焊机接地可靠、气瓶间距不小于 5m、乙炔瓶不得卧放。
3. 清理作业点周边 15m 内可燃物；地沟、孔洞必须覆盖。
4. 可燃气体检测：动火前 30 分钟内取样，LEL＜0.5% 为合格；超标立即停止。
5. 确认消防器材到位（灭火器不少于 2 只、消防水带备用）。

## 二、作业中

1. 监火人全程在场，佩戴明显标识，不得兼做其他工作。
2. 严禁在带压、带电、带料设备上动火。
3. 五级及以上大风或雨雪天气，露天动火作业停止。
4. 作业中断超过 30 分钟，重新检测合格后方可复工。

## 三、作业后

1. 关闭气源、切断焊机电源，清理焊渣。
2. 监火人留守 30 分钟复查，确认无火种后签字关闭作业票。

## 四、应急

发生火情立即切断气源电源，使用就近灭火器扑救并上报调度；无法控制时撤离并拨打 119。""",
        ),
        Sop(
            code="SOP-CS-001", title="有限空间作业安全操作规程", category="受限空间", version="v2.4",
            scope="储罐、反应釜、污水池、地沟、管廊等封闭或半封闭空间",
            legal_basis="GB 30871-2022、工贸企业有限空间作业安全规定",
            owner="安环部", review_due=today + timedelta(days=120),
            key_points=[
                "严格执行“先通风、再检测、后作业”，严禁未检测进入",
                "氧含量 19.5%～23.5%，可燃气体 LEL＜0.5%，有毒气体符合 GBZ 2.1",
                "作业人员、监护人、审批人三方签字，监护人不得少于 1 人",
                "配备三脚架、安全绳、正压式呼吸器，30 分钟内外沟通一次",
                "禁止使用纯氧通风",
            ],
            ppe=["正压式空气呼吸器", "全身式安全带", "安全绳", "防爆手电", "便携式四合一检测仪"],
            content="""## 一、准入条件

1. 办理有限空间作业票，明确作业内容、时间、人员、监护人。
2. 作业前 30 分钟内检测氧气、可燃气体、硫化氢、一氧化碳，结果记入票面。
3. 自然通风不足时使用防爆风机强制通风，通风时间不少于 15 分钟。

## 二、作业控制

1. 入口设置警戒线和警示牌，监护人持票在入口全程监护。
2. 作业人员系全身式安全带并连接安全绳，绳端固定于三脚架。
3. 每 2 小时复测一次气体；作业中断 30 分钟以上重新检测。
4. 照明使用 36V 及以下安全电压，潮湿环境 12V。

## 三、异常处置

1. 检测报警立即撤离，严禁在未防护情况下施救。
2. 人员昏迷时，监护人不得盲目下井，应使用三脚架提升并呼叫救援。

## 四、作业结束

清点人员、工具，封闭入口，作业票归档保存不少于 1 年。""",
        ),
        Sop(
            code="SOP-WH-001", title="高处作业安全操作规程", category="高处作业", version="v2.0",
            scope="坠落高度基准面 2m 及以上可能坠落的作业",
            legal_basis="GB 30871-2022、GB/T 3608",
            owner="安环部", review_due=today + timedelta(days=300),
            key_points=[
                "2m 以上作业必须办理高处作业票并系挂安全带",
                "安全带高挂低用，挂点强度不低于 15kN",
                "脚手架、梯子使用前验收挂牌",
                "六级以上大风、雷雨、大雾停止露天高处作业",
                "工具材料必须系挂或放入工具袋，严禁抛掷",
            ],
            ppe=["全身式安全带", "安全帽", "防滑鞋", "工具袋"],
            content="""## 一、作业前

1. 办理高处作业票，确认作业级别（一级 2～5m，二级 5～15m，三级 15～30m，特级 30m 以上）。
2. 检查安全带、安全绳、挂钩外观，超过检验周期的一律停用。
3. 作业面下方设置警戒区，半径不小于作业高度的 1/5。

## 二、作业中

1. 安全带必须挂在牢固构件上，禁止挂在移动或带电体上。
2. 交叉作业设置隔离层，禁止上下同时垂直作业。
3. 移动脚手架时必须先下人、清物。

## 三、作业后

拆除临时设施，恢复防护栏杆与盖板，关闭作业票。""",
        ),
        Sop(
            code="SOP-LOTO-001", title="设备检修上锁挂牌（LOTO）规程", category="机械安全", version="v1.6",
            scope="设备检修、清理、故障处理等需要进入危险能量区域的作业",
            legal_basis="GB/T 33579-2017 机械安全 防止意外启动",
            owner="设备部", review_due=today + timedelta(days=150),
            key_points=[
                "断电、泄压、排空、冷却、解除储能，六步隔离缺一不可",
                "一人一锁一牌，钥匙由本人保管，禁止代管",
                "检修完成由挂牌人本人取锁，任何人不得代替",
                "多工种作业使用群锁箱，最后一人取锁后方可送电",
            ],
            ppe=["绝缘手套", "护目镜", "安全帽"],
            content="""## 一、能量隔离六步法

1. 通知：告知受影响岗位设备将停机。
2. 关机：按规程正常停机，不得带载断电。
3. 隔离：断开主开关、关闭阀门、加装盲板。
4. 上锁挂牌：每人一把锁一个牌，注明姓名、时间、原因。
5. 释放残能：泄压、排空、冷却、弹簧释能、电容放电。
6. 验证：试启动确认无动作，用验电笔确认无电压。

## 二、恢复送电

1. 清点工具、人员撤离、防护罩复位。
2. 挂牌人本人取锁，确认群锁箱清空。
3. 通知岗位，按规程送电试运行。""",
        ),
        Sop(
            code="SOP-EL-001", title="临时用电作业安全规程", category="临时用电", version="v1.2",
            scope="施工、检修临时接线及移动电气设备使用",
            legal_basis="GB 30871-2022、JGJ 46 施工现场临时用电安全技术规范",
            owner="设备部", review_due=today + timedelta(days=90),
            key_points=[
                "临时用电必须办理作业票，由持证电工接线",
                "执行 TN-S 三级配电、两级漏电保护，一机一闸一漏一箱",
                "漏电保护器动作电流不大于 30mA，动作时间不大于 0.1s",
                "电缆架空敷设，不得泡水、碾压、与金属构件直接接触",
                "作业结束立即拆除，不得长期保留",
            ],
            ppe=["绝缘手套", "绝缘鞋", "验电笔"],
            content="""## 一、接电前

1. 核算负荷，选择匹配的开关与导线截面。
2. 检查配电箱、漏电保护器完好，箱体接地可靠。

## 二、使用中

1. 每日班前检查电缆绝缘、插头插座。
2. 严禁私自增加负荷或一闸多机。

## 三、拆除

作业完成后由电工拆除并回收电缆，票证关闭。""",
        ),
        Sop(
            code="SOP-FK-001", title="叉车作业安全操作规程", category="厂内交通", version="v1.1",
            scope="厂内叉车装卸、搬运作业",
            legal_basis="GB/T 10827.1 工业车辆 安全要求",
            owner="物流部", review_due=today + timedelta(days=240),
            key_points=[
                "持证上岗，作业前执行班前点检",
                "货叉离地 300mm 行驶，门架后倾",
                "限速 5km/h，转弯、路口鸣笛减速",
                "严禁货叉载人、超载、偏载",
                "停车熄火、拔钥匙、货叉落地",
            ],
            ppe=["安全帽", "反光背心", "安全鞋"],
            content="""## 一、班前点检

检查制动、转向、喇叭、灯光、轮胎、货叉、液压油位，填写点检表。

## 二、作业要求

1. 载货行驶时货叉离地 300mm，门架后倾。
2. 视线受阻时倒车行驶或设引导人员。
3. 上下坡道不得转向，重载下坡倒行。

## 三、停放

货叉落地、手刹拉紧、熄火拔钥匙，停放在指定区域。""",
        ),
    ]
    db.add_all(sops)

    jsa = Jsa(
        code="JSA-20261208-001", task_name="3# 储罐人孔法兰更换", area="罐区 B 区",
        department="一车间", work_date=today, risk_level="high", status="approved",
        created_by="张伟", approved_by="李海涛", approved_at=datetime.now() - timedelta(hours=3),
        steps=[
            {"seq": 1, "step": "办理作业票、隔离储罐", "hazard": "残液、残压未泄尽",
             "consequence": "中毒、灼伤", "likelihood": 3, "severity": 4,
             "controls": "加盲板隔离、泄压排空、上锁挂牌", "residual": "medium", "responsible": "赵磊"},
            {"seq": 2, "step": "拆卸法兰螺栓", "hazard": "扳手滑脱、物体打击",
             "consequence": "手部受伤", "likelihood": 3, "severity": 2,
             "controls": "使用防爆扳手、佩戴防割手套、设置接液盘", "residual": "low", "responsible": "张伟"},
            {"seq": 3, "step": "更换垫片", "hazard": "可燃气体泄漏遇火源",
             "consequence": "火灾爆炸", "likelihood": 2, "severity": 5,
             "controls": "作业前气体检测、使用防爆工具、禁止动火", "residual": "medium", "responsible": "张伟"},
            {"seq": 4, "step": "恢复法兰、气密试验", "hazard": "试压超压",
             "consequence": "垫片崩出伤人", "likelihood": 2, "severity": 3,
             "controls": "按 1.5 倍设计压力分级升压、人员撤离至侧面", "residual": "low", "responsible": "赵磊"},
        ],
    )
    db.add(jsa)
    db.flush()

    now = datetime.now()
    permits = [
        Permit(
            ptw_no="HWP-20261208-001", ptype="hot_work", title="罐区 B 区管道补焊",
            area="罐区 B 区", jsa_id=jsa.id, status="pending", applicant="张伟", guardian="赵磊",
            valid_from=now, valid_to=now + timedelta(hours=8),
            gas_test={"o2": 20.9, "lel": 0, "h2s": 0, "co": 0, "at": now.isoformat(timespec="minutes")},
            checklist=[
                {"item": "动火作业票已办理", "checked": True, "by": "张伟"},
                {"item": "周边 15m 可燃物已清理", "checked": True, "by": "张伟"},
                {"item": "可燃气体检测合格", "checked": True, "by": "赵磊"},
                {"item": "消防器材到位", "checked": True, "by": "赵磊"},
                {"item": "监火人已指定", "checked": False, "by": ""},
            ],
            approvals=[],
        ),
        Permit(
            ptw_no="CSP-20261208-001", ptype="confined_space", title="污水池清淤",
            area="污水处理站", status="active", applicant="赵磊", guardian="李海涛",
            valid_from=now - timedelta(hours=1), valid_to=now + timedelta(hours=5),
            gas_test={"o2": 20.4, "lel": 0, "h2s": 2, "co": 3, "at": now.isoformat(timespec="minutes")},
            checklist=[
                {"item": "作业票已审批", "checked": True, "by": "李海涛"},
                {"item": "强制通风 15 分钟", "checked": True, "by": "赵磊"},
                {"item": "四合一检测仪在校准有效期", "checked": True, "by": "赵磊"},
                {"item": "三脚架、安全绳到位", "checked": True, "by": "赵磊"},
            ],
            approvals=[{"role": "安全审批", "name": "李海涛", "result": "approve",
                        "at": (now - timedelta(hours=2)).isoformat(timespec="seconds"), "comment": "同意作业"}],
        ),
        Permit(
            ptw_no="WWP-20261207-002", ptype="work_at_height", title="厂房照明灯具更换",
            area="一号厂房", status="pending", applicant="张伟", guardian="赵磊",
            valid_from=now, valid_to=now + timedelta(hours=4),
            checklist=[{"item": "高处作业票已办理", "checked": True, "by": "张伟"},
                       {"item": "升降平台验收合格", "checked": True, "by": "赵磊"}],
            gas_test={}, approvals=[],
        ),
    ]
    db.add_all(permits)

    hazards = [
        Hazard(code="HZ-20261208-001", location="一车间 3# 线东侧", category="用电",
               description="配电箱门缺失，带电端子裸露，周边有积水", severity="major",
               status="assigned", reporter="张伟", assignee="设备部 王强",
               due_date=today + timedelta(days=2),
               geo={"lat": 39.0842, "lng": 117.2009, "accuracy": 12}),
        Hazard(code="HZ-20261208-002", location="成品库 2 号通道", category="消防",
               description="消防通道被托盘占用约 1.5m", severity="general",
               status="reported", reporter="赵磊", due_date=today + timedelta(days=1)),
        Hazard(code="HZ-20261207-003", location="罐区 B 区", category="防护",
               description="爬梯护笼底部两处连接螺栓锈蚀断裂", severity="critical",
               status="rectifying", reporter="赵磊", assignee="设备部 王强",
               due_date=today, geo={"lat": 39.0845, "lng": 117.2012}),
    ]
    db.add_all(hazards)

    certs = [
        Certificate(user_id=zhang.id, name="低压电工作业操作证", cert_no="T120101199001011234",
                    issuer="天津市应急管理局", issued_on=today - timedelta(days=1700),
                    expires_on=today + timedelta(days=23)),
        Certificate(user_id=zhang.id, name="熔化焊接与热切割作业证", cert_no="T120101199001015678",
                    issuer="天津市应急管理局", issued_on=today - timedelta(days=1500),
                    expires_on=today + timedelta(days=48)),
        Certificate(user_id=zhao.id, name="有限空间作业培训合格证", cert_no="YX-2024-0871",
                    issuer="公司安环部", issued_on=today - timedelta(days=330),
                    expires_on=today + timedelta(days=12)),
        Certificate(user_id=li.id, name="安全生产管理人员资格证", cert_no="AQ-2023-1120",
                    issuer="天津市应急管理局", issued_on=today - timedelta(days=700),
                    expires_on=today + timedelta(days=310)),
    ]
    db.add_all(certs)

    db.add_all([
        TrainingRecord(user_id=zhang.id, course="动火作业安全", trained_on=today - timedelta(days=90), hours=4),
        TrainingRecord(user_id=zhang.id, course="有限空间作业", trained_on=today - timedelta(days=60), hours=8),
        TrainingRecord(user_id=zhao.id, course="班组长安全管理", trained_on=today - timedelta(days=30), hours=16),
    ])
    db.commit()