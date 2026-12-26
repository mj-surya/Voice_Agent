from conftest import last_link_token, login, register


def _invite_and_join(client, owner, email, role):
    r = owner.post("/api/v1/workspace/invitations", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    token = last_link_token("accept-invite")
    member = register(client, email, "Own Biz")
    assert member.post("/api/v1/invitations/accept", ws=None, json={"token": token}).status_code == 200
    member.workspace_id = owner.workspace_id
    return member


def test_invite_requires_plan_capacity(client):
    owner = register(client)
    # No subscription => 1 user allowed
    r = owner.post("/api/v1/workspace/invitations", json={"email": "x@example.com", "role": "viewer"})
    assert r.status_code == 402


def test_roles_and_permissions_enforced(client):
    owner = register(client)
    owner.post("/api/v1/billing/subscription", json={"plan_code": "growth", "billing_cycle": "monthly"})
    viewer = _invite_and_join(client, owner, "v@example.com", "viewer")
    assert viewer.get("/api/v1/workspace").json()["role"]["key"] == "viewer"
    assert viewer.patch("/api/v1/workspace", json={"name": "Nope"}).status_code == 403
    assert viewer.post("/api/v1/workspace/invitations", json={"email": "z@example.com", "role": "viewer"}).status_code == 403
    assert viewer.get("/api/v1/workspace/members").status_code == 403
    assert viewer.get("/api/v1/billing/subscription").status_code == 403
    assert viewer.get("/api/v1/dashboard/summary").status_code == 200


def test_admin_cannot_grant_owner_or_touch_owner(client):
    owner = register(client)
    owner.post("/api/v1/billing/subscription", json={"plan_code": "growth", "billing_cycle": "monthly"})
    admin = _invite_and_join(client, owner, "adm@example.com", "admin")
    assert admin.post("/api/v1/workspace/invitations", json={"email": "o2@example.com", "role": "owner"}).status_code == 403
    members = admin.get("/api/v1/workspace/members").json()["members"]
    owner_member = next(m for m in members if m["role"] == "owner")
    assert admin.delete(f"/api/v1/workspace/members/{owner_member['id']}").status_code == 403
    assert admin.patch(f"/api/v1/workspace/members/{owner_member['id']}", json={"role": "viewer"}).status_code == 403


def test_role_change_and_removal_revokes_access(client):
    owner = register(client)
    owner.post("/api/v1/billing/subscription", json={"plan_code": "growth", "billing_cycle": "monthly"})
    m = _invite_and_join(client, owner, "m@example.com", "analyst")
    mid = next(x["id"] for x in owner.get("/api/v1/workspace/members").json()["members"] if x["email"] == "m@example.com")
    assert owner.patch(f"/api/v1/workspace/members/{mid}", json={"role": "manager"}).status_code == 200
    assert m.get("/api/v1/workspace").json()["role"]["key"] == "manager"
    assert owner.delete(f"/api/v1/workspace/members/{mid}").status_code == 200
    assert m.get("/api/v1/workspace").status_code == 404
    logs = owner.get("/api/v1/audit-logs").json()
    assert {"member.role_changed", "member.removed", "member.invited"} <= {l["action"] for l in logs}


def test_invitation_bound_to_email(client):
    owner = register(client)
    owner.post("/api/v1/billing/subscription", json={"plan_code": "growth", "billing_cycle": "monthly"})
    owner.post("/api/v1/workspace/invitations", json={"email": "right@example.com", "role": "viewer"})
    token = last_link_token("accept-invite")
    wrong = register(client, "wrong@example.com", "Wrong Co")
    assert wrong.post("/api/v1/invitations/accept", ws=None, json={"token": token}).status_code == 403
