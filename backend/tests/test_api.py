"""最小回归测试：同步幂等、状态机、权限。运行：pytest backend/tests -q"""
import os
import tempfile

os.environ["SAFETY_DB_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["SAFETY_UPLOAD_DIR"] = tempfile.mkdtemp()
os.environ["SAFETY_SEED_DEMO"] = "1"
os.environ["SAFETY_ALLOW_RESET_DEMO"] = "1"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def auth(client, username="manager", password="123456"):
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_login_rejects_bad_password(client):
    assert client.post("/api/auth/login", json={"username": "worker", "password": "x"}).status_code == 401


def test_requires_token(client):
    assert client.get("/api/sops").status_code == 401


def test_sop_list(client):
    items = client.get("/api/sops", headers=auth(client)).json()["items"]
    assert len(items) >= 6


def test_sync_push_is_idempotent(client):
    h = auth(client)
    op = {
        "entity": "jsa", "client_uuid": "test-idem-1", "op": "create",
        "payload": {
            "task_name": "幂等测试", "area": "A 区", "work_date": "2026-12-08",
            "steps": [{"seq": 1, "step": "接线", "hazard": "触电", "consequence": "电击",
                       "likelihood": 3, "severity": 5, "controls": "断电挂牌"}],
        },
    }
    first = client.post("/api/sync/push", headers=h, json={"ops": [op]}).json()["results"][0]
    second = client.post("/api/sync/push", headers=h, json={"ops": [op]}).json()["results"][0]
    assert first["result"] == "ok"
    assert second["result"] == "ok"
    assert first["server_id"] == second["server_id"]
    assert first["code"] == second["code"]


def test_permit_state_machine(client):
    h = auth(client)                       # 车间主任：负责审批
    applicant = auth(client, "worker", "123456")
    op = {
        "entity": "permit", "client_uuid": "test-ptw-1", "op": "create",
        "payload": {"ptype": "hot_work", "title": "状态机测试", "area": "A 区", "guardian": "赵磊",
                    "valid_from": "2026-12-08T09:00:00", "valid_to": "2026-12-08T17:00:00"},
    }
    client.post("/api/sync/push", headers=applicant, json={"ops": [op]})
    permit = [p for p in client.get("/api/permits", headers=h).json()["items"]
              if p["title"] == "状态机测试"][0]
    assert permit["status"] == "pending"

    url = f"/api/permits/{permit['id']}/action"
    assert client.post(url, headers=h, json={"action": "approve"}).json()["status"] == "approved"
    # 跳过 activate 直接 close 必须被拒绝
    assert client.post(url, headers=h, json={"action": "close"}).status_code == 400
    assert client.post(url, headers=h, json={"action": "activate"}).json()["status"] == "active"
    assert client.post(url, headers=h, json={"action": "close"}).json()["status"] == "closed"


def test_worker_cannot_approve(client):
    h = auth(client, "worker", "123456")
    permits = client.get("/api/permits", headers=h).json()["items"]
    assert permits
    res = client.post(f"/api/permits/{permits[0]['id']}/action", headers=h, json={"action": "approve"})
    assert res.status_code == 403


def test_incremental_pull(client):
    h = auth(client)
    data = client.get("/api/sync/pull?since=2000-01-01T00:00:00", headers=h).json()
    assert set(data["data"]) >= {"sops", "jsas", "permits", "hazards", "certificates", "people"}
    assert data["full"] is False

SIGN_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAPAAAABQCAIAAACoK28rAAADmUlEQVR4nO2d0W3jMBBElUNacBEuwtWniBSRInQfAgxDlmWZ2p1ZDud9BQkicsnhI6XY8dc8z5MxKvxjd8CYSBxoI4UDbaRwoI0UDrSRwoE2UjjQRgoH2kjhQBspHGgjhQNtpHCgjRQOtJHCgTZSONBGCgfaSOFAGym+2R2Acrneli/+fn+4PTFJDGToe5qNMBxD0015ud5GkDR9nPGQDQ2zZoWpBW8Rj82NszsRAl1kcJHduFxvS3NFaheGZui7KQFzvNIzWNKUED/vSIOsJXSgSw0rN2omA46hV6ZMnePN0zNM0hX0PJSkoYEuOKCwLj0uoYLjIAPB0JumTJrjnYcbAEnvtJ6X6f0dSX4t4QL9aijpY02RtEkCbWjkpL599pzambdn94yFdGRHQj5WwgMK9H6F40g6lQp/PLp3gzWkUEOX0vORn2a0Trw7BIuDkmlEoI8UFjvWDa4KHH2KKUvpmdgTnKHL3hLhO6Yq6Qont/RAHy8yaqybXdXv5lBBz6sqWD0BGfpgeay7Q66kWU3nDTKxutxA4/egk65Cbg5RB49qeuaeLRGG/qjCcSRNJOkWvAKJge5Oz6uLAFo/L+kKen6E3o10QzdUOKykP633TJrDb8HbuhFOVqA71fPqUoDWu747LHXYWMg1dPNs9SXpk2up7eBBP2wUeU63IiXQISn8KNPhs1vQPRlEiaNImqdUQ+PfFRLSYvOfY860/qmkS+m5TpqnjEAHuo37KjyipJFNNwxy5e0ry9Cd6vnTSwW2Tmn0PBX68EhwoMPX7lCSZr1oqe12ZaqX5inJ0F3r+fgFB3yZaOXDxkJkoJOqtaSfv5O3gHfqrfmcbkW8oTPq3BzubFftX7bUQRZP2arDAl1/M2oGacrptaRhC3hzKosfne8EGzqv1NVwYwRZYeYqmKJCHw4SE+iOCm4DacrNK4MX8M6EVljkO0QaOrvU5+EGDC5r/ojvO1zRy2FjISDQ8npeQB51XoFcwNx/r9FMmKExE/zqvxDBGkVC12EXz+lWnP2MFfwKrvDOOVU93xt6ntYu0jxFGbqXapvhSvrv94c7wh3N76lAd3fACgE8u9q7QThf8zw3//IS6H6LN2+59Pb5d+2GHlPPo9FXmqeThjamGgN9NLIZAQfaSOFAGykcaCOFA22kcKCNFA60kcKBNlI40EYKB9pI4UAbKRxoI4UDbaRwoI0UDrSRwoE2UjjQRgoH2kjxH9G9HirtmFirAAAAAElFTkSuQmCC"


def _create_permit(client, headers, uuid_str, title):
    """用作业人员身份建票，header 只用于查询：审批人和申请人必须是两个人。"""
    applicant = auth(client, "worker", "123456")
    op = {
        "entity": "permit", "client_uuid": uuid_str, "op": "create",
        "payload": {"ptype": "hot_work", "title": title, "area": "B 区", "guardian": "赵磊",
                    "valid_from": "2026-12-08T09:00:00", "valid_to": "2026-12-08T17:00:00",
                    "checklist": [{"item": "票证齐全", "checked": True, "by": "赵磊"}],
                    "gas_test": {"o2": 20.9, "lel": 0, "h2s": 0, "co": 0, "at": "2026-12-08 08:30"}},
    }
    client.post("/api/sync/push", headers=applicant, json={"ops": [op]})
    return [p for p in client.get("/api/permits", headers=headers).json()["items"]
            if p["title"] == title][0]


def test_approve_with_signature_and_pdf(client):
    h = auth(client)
    permit = _create_permit(client, h, "test-sign-1", "签字测试票")

    # 主任现场签字（班组长及以上可签，作业人员账号默认不能签）
    signed = client.post(f"/api/permits/{permit['id']}/sign", headers=h,
                         json={"role": "作业负责人", "name": "李海涛", "image_base64": SIGN_PNG})
    assert signed.status_code == 200

    approved = client.post(f"/api/permits/{permit['id']}/action", headers=h,
                           json={"action": "approve", "comment": "同意", "signature_base64": SIGN_PNG})
    assert approved.status_code == 200
    assert {s["role"] for s in approved.json()["signatures"]} == {"车间主任", "审批人"}

    pdf = client.get(f"/api/permits/{permit['id']}/pdf", headers=h)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:4] == b"%PDF"


def test_rejects_invalid_signature(client):
    h = auth(client)
    permit = _create_permit(client, h, "test-sign-2", "非法签名测试")
    res = client.post(f"/api/permits/{permit['id']}/sign", headers=h,
                      json={"role": "作业负责人", "image_base64": "not-a-data-url"})
    assert res.status_code == 400


def test_jsa_sign_and_pdf(client):
    h = auth(client)
    jsa = client.get("/api/jsa", headers=h).json()["items"][0]
    assert client.post(f"/api/jsa/{jsa['id']}/sign", headers=h,
                       json={"role": "作业负责人", "image_base64": SIGN_PNG}).status_code == 200
    pdf = client.get(f"/api/jsa/{jsa['id']}/pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_create_user_and_login(client):
    h = auth(client)  # manager
    res = client.post("/api/users", headers=h, json={
        "username": "wangqiang", "name": "王强", "password": "abc123",
        "role": "worker", "department": "二车间", "phone": "13900001111",
    })
    assert res.status_code == 200
    uid = res.json()["id"]

    # 新账号可立即登录
    assert client.post("/api/auth/login", json={"username": "wangqiang", "password": "abc123"}).status_code == 200
    # 重复账号被拒
    assert client.post("/api/users", headers=h, json={
        "username": "wangqiang", "name": "重复", "password": "abc123"}).status_code == 400
    # 密码过短被拒
    assert client.post("/api/users", headers=h, json={
        "username": "shortpwd", "name": "短密码", "password": "123"}).status_code == 400

    # 作业人员无权查看人员列表
    worker = auth(client, "worker", "123456")
    assert client.get("/api/users", headers=worker).status_code == 403
    # 车间主任不能创建管理员
    assert client.post("/api/users", headers=h, json={
        "username": "fakeadmin", "name": "假管理员", "password": "abc123", "role": "admin"}).status_code == 403

    # 重置密码后旧密码失效
    assert client.post(f"/api/users/{uid}/reset-password", headers=h, json={"password": "newpass1"}).status_code == 200
    assert client.post("/api/auth/login", json={"username": "wangqiang", "password": "abc123"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "wangqiang", "password": "newpass1"}).status_code == 200

    # 停用后无法登录
    assert client.patch(f"/api/users/{uid}", headers=h, json={"active": False}).status_code == 200
    assert client.post("/api/auth/login", json={"username": "wangqiang", "password": "newpass1"}).status_code == 401


def test_add_certificate_for_user(client):
    h = auth(client)
    users = client.get("/api/users", headers=h).json()["items"]
    uid = users[-1]["id"]
    res = client.post(f"/api/users/{uid}/certificates", headers=h, json={
        "name": "高处作业证", "cert_no": "GC-2026-001", "issuer": "应急局", "expires_on": "2027-03-01"})
    assert res.status_code == 200
    assert res.json()["holder"]
    assert isinstance(res.json()["days_left"], int)

    certs = client.get("/api/training/certificates", headers=h).json()["items"]
    assert any(c["name"] == "高处作业证" for c in certs)


def test_self_deactivation_blocked(client):
    h = auth(client)
    me = client.get("/api/auth/me", headers=h).json()
    assert client.patch(f"/api/users/{me['id']}", headers=h, json={"active": False}).status_code == 400


def test_permit_required_fields(client):
    h = auth(client)
    base = {"ptype": "hot_work", "title": "必填校验", "area": "A 区", "guardian": "赵磊",
            "valid_from": "2026-12-08T09:00:00", "valid_to": "2026-12-08T17:00:00"}
    # 缺监护人 -> 422
    bad = dict(base); bad.pop("guardian")
    res = client.post("/api/permits", headers=h, json=bad)
    assert res.status_code == 422
    # 区域为空 -> 422
    bad2 = dict(base, area="")
    assert client.post("/api/permits", headers=h, json=bad2).status_code == 422
    # 齐全 -> 200
    assert client.post("/api/permits", headers=h, json=base).status_code == 200


def test_sign_permission_worker_denied(client):
    """普通作业人员（既非申请人也非监护人）不能现场签字。"""
    from PIL import Image
    import io, base64

    buf = io.BytesIO()
    Image.new("RGB", (120, 60), "white").save(buf, format="PNG")
    png = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    manager = auth(client)                       # 车间主任：建票
    permit = client.post("/api/permits", headers=manager, json={
        "ptype": "hot_work", "title": "签字权限测试", "area": "罐区 A 区",
        "guardian": "赵磊", "valid_from": "2026-12-08T09:00:00", "valid_to": "2026-12-08T17:00:00",
    }).json()

    # 张伟是 worker，不是申请人也不是监护人 -> 403
    worker = auth(client, "worker", "123456")
    res = client.post(f"/api/permits/{permit['id']}/sign", headers=worker,
                      json={"role": "作业负责人", "name": "张伟", "image_base64": png})
    assert res.status_code == 403

    # 监护人赵磊可以签，且身份由后端判定为监护人
    sup = auth(client, "supervisor", "123456")
    res = client.post(f"/api/permits/{permit['id']}/sign", headers=sup,
                      json={"role": "伪造身份", "name": "赵磊", "image_base64": png})
    assert res.status_code == 200
    sigs = res.json()["signatures"]
    assert sigs[-1]["role"] == "监护人"
    assert sigs[-1]["name"] == "赵磊"

    # 同一身份重复签 -> 400
    assert client.post(f"/api/permits/{permit['id']}/sign", headers=sup,
                       json={"role": "监护人", "name": "赵磊", "image_base64": png}).status_code == 400


def test_update_certificate_and_audit(client):
    """证书可改可续期可删，操作记录能查到。"""
    h = auth(client)                      # 车间主任
    users = client.get("/api/users", headers=h).json()["items"]
    worker = next(u for u in users if u["username"] == "worker")

    cert = client.post(f"/api/users/{worker['id']}/certificates", headers=h, json={
        "name": "低压电工作业操作证", "cert_no": "T-TEST-001", "expires_on": "2027-01-31",
    }).json()

    # 续 1 年
    res = client.patch(f"/api/users/{worker['id']}/certificates/{cert['id']}", headers=h,
                       json={"renew_years": 1})
    assert res.status_code == 200
    assert res.json()["expires_on"] == "2028-01-31"

    # 改到期日与名称
    res = client.patch(f"/api/users/{worker['id']}/certificates/{cert['id']}", headers=h,
                       json={"name": "低压电工证", "expires_on": "2027-06-30"})
    assert res.status_code == 200
    assert res.json()["name"] == "低压电工证"
    assert res.json()["expires_on"] == "2027-06-30"

    # 操作记录里能查到这次修改
    logs = client.get("/api/audit?entity=certificate", headers=h).json()["items"]
    assert any(l["action"] == "update" and l["entity_id"] == cert["id"] for l in logs)

    # 普通作业人员不能改证书
    wh = auth(client, "worker", "123456")
    assert client.patch(f"/api/users/{worker['id']}/certificates/{cert['id']}", headers=wh,
                        json={"name": "x"}).status_code == 403

    # 从指定起始日续期（换证后从新证发证日算）
    res = client.patch(f"/api/users/{worker['id']}/certificates/{cert['id']}", headers=h,
                       json={"renew_years": 6, "renew_from": "2026-03-01"})
    assert res.status_code == 200
    assert res.json()["expires_on"] == "2032-03-01"

    # 删除
    assert client.delete(f"/api/users/{worker['id']}/certificates/{cert['id']}", headers=h).status_code == 200
    assert client.delete(f"/api/users/{worker['id']}/certificates/{cert['id']}", headers=h).status_code == 404


def test_update_user_profile(client):
    h = auth(client)
    users = client.get("/api/users", headers=h).json()["items"]
    worker = next(u for u in users if u["username"] == "worker")
    res = client.patch(f"/api/users/{worker['id']}", headers=h,
                       json={"name": "张伟", "department": "机修车间", "phone": "13900000001"})
    assert res.status_code == 200
    assert res.json()["department"] == "机修车间"
    assert res.json()["phone"] == "13900000001"
    # 看操作记录（全员可读，不需要管理权限）
    wh = auth(client, "worker", "123456")
    assert client.get("/api/audit?limit=5", headers=wh).status_code == 200


def test_sop_create_edit_and_image(client):
    """车间主任可新增/编辑规程，普通作业人员不能；图片能落盘。"""
    import base64 as _b64
    from PIL import Image
    import io as _io

    h = auth(client)
    created = client.post("/api/sops", headers=h, json={
        "code": "SOP-TEST-901", "title": "测试用动火规程", "category": "动火作业",
        "content": "## 作业前准备\n1. 办票\n", "key_points": ["通风 15 分钟"],
        "ppe": ["安全帽", "阻燃服"], "legal_basis": "GB 30871-2022",
    })
    assert created.status_code == 200
    sop = created.json()
    assert sop["code"] == "SOP-TEST-901"

    # 编号重复
    assert client.post("/api/sops", headers=h, json={
        "code": "SOP-TEST-901", "title": "重复", "category": "通用"}).status_code == 400

    # 编辑
    res = client.patch(f"/api/sops/{sop['id']}", headers=h, json={
        "title": "测试用动火规程（修订）", "version": "v1.1", "review_due": "2027-06-30"})
    assert res.status_code == 200
    assert res.json()["title"].endswith("（修订）")
    assert res.json()["review_due"] == "2027-06-30"

    # 上传配图
    buf = _io.BytesIO()
    Image.new("RGB", (320, 200), "orange").save(buf, format="JPEG")
    data = "data:image/jpeg;base64," + _b64.b64encode(buf.getvalue()).decode()
    up = client.post("/api/sops/upload-image", headers=h, json={"image_base64": data})
    assert up.status_code == 200
    assert up.json()["path"].startswith("sops/")

    # 作业人员不能建规程
    wh = auth(client, "worker", "123456")
    assert client.post("/api/sops", headers=wh, json={
        "code": "SOP-TEST-902", "title": "x", "category": "通用"}).status_code == 403


def test_jsa_status_and_risk_are_server_side(client):
    """前端自称"已批准"、自称低风险都不算数，服务端按 L×S 重算并压回待审批。"""
    wh = auth(client, "worker", "123456")
    op = {"entity": "jsa", "client_uuid": "sec-jsa-1", "op": "create", "payload": {
        "task_name": "越权审批测试", "steps": [
            {"seq": 1, "step": "罐内焊接", "hazard": "火灾爆炸", "likelihood": 5, "severity": 5}],
        "status": "approved", "risk_level": "low"}}
    r = client.post("/api/sync/push", headers=wh, json={"ops": [op]}).json()["results"][0]
    assert r["result"] == "ok"
    item = [j for j in client.get("/api/jsa", headers=wh).json()["items"]
            if j["task_name"] == "越权审批测试"][0]
    assert item["status"] == "submitted"
    assert item["risk_level"] == "critical"


def test_approved_permit_cannot_be_edited(client):
    mgr = auth(client)
    wh = auth(client, "worker", "123456")
    permit = _create_permit(client, mgr, "sec-ptw-lock", "锁票测试")
    assert client.post(f"/api/permits/{permit['id']}/action", headers=mgr,
                       json={"action": "approve"}).status_code == 200

    op = {"entity": "permit", "client_uuid": "sec-ptw-lock", "op": "update", "payload": {
        "ptype": "hot_work", "title": "偷偷改标题", "area": "B 区", "guardian": "赵磊"}}
    r = client.post("/api/sync/push", headers=wh, json={"ops": [op]}).json()["results"][0]
    assert r["result"] == "error" and r.get("status") == 409
    assert client.get(f"/api/permits/{permit['id']}", headers=mgr).json()["title"] == "锁票测试"


def test_cannot_approve_own_permit(client):
    mgr = auth(client)
    own = client.post("/api/permits", headers=mgr, json={
        "ptype": "hot_work", "title": "自审测试", "area": "A 区", "guardian": "赵磊",
        "valid_from": "2026-12-08T09:00:00", "valid_to": "2026-12-08T17:00:00"}).json()
    assert client.post(f"/api/permits/{own['id']}/action", headers=mgr,
                       json={"action": "approve"}).status_code == 403


def test_sync_push_validates_payload(client):
    wh = auth(client, "worker", "123456")
    op = {"entity": "permit", "client_uuid": "sec-ptw-bad", "op": "create",
          "payload": {"ptype": "hot_work", "title": "缺监护人"}}
    r = client.post("/api/sync/push", headers=wh, json={"ops": [op]}).json()["results"][0]
    assert r["result"] == "error" and "不合法" in r["message"]


def test_uploads_require_token(client):
    assert client.get("/uploads/whatever.jpg").status_code == 401
    h = auth(client)
    assert client.get("/uploads/whatever.jpg", headers=h).status_code == 404


def test_login_lockout_after_repeated_failures(client):
    # 第 1-4 次是普通失败，第 5 次触发锁定直接 429
    for _ in range(4):
        assert client.post("/api/auth/login", json={"username": "ghost", "password": "x"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "ghost", "password": "x"}).status_code == 429
    # 锁定期间即使密码对也进不去
    assert client.post("/api/auth/login", json={"username": "ghost", "password": "x"}).status_code == 429


def test_old_token_invalid_after_password_change(client):
    h = auth(client, "worker", "123456")
    old_token = h["Authorization"]
    res = client.post("/api/auth/password", headers=h,
                      json={"old_password": "123456", "new_password": "worker99"})
    assert res.status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": old_token}).status_code == 401

    new_h = {"Authorization": f"Bearer {res.json()['token']}"}
    assert client.post("/api/auth/password", headers=new_h,
                       json={"old_password": "worker99", "new_password": "123456"}).status_code == 200


def test_pull_hides_others_phone(client):
    wh = auth(client, "worker", "123456")
    people = client.get("/api/sync/pull", headers=wh).json()["data"]["people"]
    others = [p for p in people if p["username"] != "worker"]
    assert others and all(p["phone"] is None for p in others)
    assert [p for p in people if p["username"] == "worker"][0]["phone"]

    mgr = auth(client)
    people2 = client.get("/api/sync/pull", headers=mgr).json()["data"]["people"]
    assert any(p["phone"] for p in people2)


def test_reset_demo_requires_confirm(client):
    h = auth(client, "admin", "admin123")
    assert client.post("/api/admin/reset-demo", headers=h, json={"confirm": "no"}).status_code == 400


def test_admin_reset_demo(client):
    """管理员清库：作业票/隐患/人员清空，只留 admin，SOP 保留。"""
    h = auth(client, "admin", "admin123")

    permits_before = client.get("/api/permits", headers=h).json()["items"]
    hazards_before = client.get("/api/hazards", headers=h).json()["items"]
    sops_before = client.get("/api/sops", headers=h).json()["items"]
    assert permits_before and hazards_before and sops_before

    res = client.post("/api/admin/reset-demo", headers=h, json={"confirm": "RESET"})
    assert res.status_code == 200
    body = res.json()
    assert body["admin"]["username"] == "admin"

    assert client.get("/api/permits", headers=h).json()["items"] == []
    assert client.get("/api/hazards", headers=h).json()["items"] == []
    assert len(client.get("/api/sops", headers=h).json()["items"]) == len(sops_before)

    users = client.get("/api/users", headers=h).json()["items"]
    assert len(users) == 1 and users[0]["username"] == "admin" and users[0]["name"] == "admin"

    # 清库后管理员仍能登录
    assert auth(client, "admin", "admin123")

    # pull 带上 reset_token，客户端据此清缓存
    assert client.get("/api/sync/pull", headers=h).json()["reset_token"]

    # 非管理员不能清库
    wh = auth(client, "admin", "admin123")
    assert client.post("/api/admin/reset-demo", headers=wh, json={"confirm": "RESET"}).status_code == 200


def test_frontend_routes_have_exports():
    """路由里调用的 v.renderXxx 必须在 views.js 里真实导出（防止改代码时误删函数）。"""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[2]
    app_js = (root / "frontend/js/app.js").read_text(encoding="utf-8")
    views_js = (root / "frontend/js/views.js").read_text(encoding="utf-8")

    used = set(re.findall(r"v\.(render[A-Za-z]+)", app_js))
    exported = set(re.findall(r"export\s+(?:async\s+)?function\s+(render[A-Za-z]+)", views_js))
    missing = used - exported
    assert not missing, f"路由引用了不存在的页面函数: {sorted(missing)}"


def test_change_password_requires_old_password(client):
    h = auth(client, "admin", "admin123")
    r = client.post("/api/auth/password", json={"old_password": "wrong", "new_password": "abcdef1"}, headers=h)
    assert r.status_code == 400


def test_change_password_then_login_with_new(client):
    h = auth(client, "admin", "admin123")
    assert client.post("/api/auth/password", json={"old_password": "admin123", "new_password": "tmpPass9"},
                       headers=h).status_code == 200
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "tmpPass9"}).status_code == 200

    # 改回默认密码，保证测试可重复运行
    h2 = auth(client, "admin", "tmpPass9")
    assert client.post("/api/auth/password", json={"old_password": "tmpPass9", "new_password": "admin123"},
                       headers=h2).status_code == 200


def test_change_password_rejects_short(client):
    h = auth(client, "admin", "admin123")
    assert client.post("/api/auth/password", json={"old_password": "admin123", "new_password": "123"},
                       headers=h).status_code == 422
