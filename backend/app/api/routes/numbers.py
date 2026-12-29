from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import WorkspaceContext, require_permission
from app.core.errors import AppError, NotFound
from app.core.ratelimit import rate_limit
from app.models import Agent, PhoneNumber
from app.services import audit, connections
from app.services import numbers as svc

router = APIRouter(tags=["numbers"])
VIEW, MANAGE = require_permission("numbers.view"), require_permission("numbers.manage")


def _number(ctx: WorkspaceContext, number_id: str) -> PhoneNumber:
    n = ctx.db.get(PhoneNumber, number_id)
    if not n or n.workspace_id != ctx.workspace_id or n.status == "released":
        raise NotFound("Phone number")
    return n


@router.get("/numbers")
def list_numbers(ctx: WorkspaceContext = Depends(VIEW)):
    rows = ctx.db.scalars(select(PhoneNumber).where(PhoneNumber.status != "released").order_by(PhoneNumber.created_at)).all()
    account = connections.ensure_account(ctx.db, ctx.workspace_id)
    if account:
        ctx.db.commit()
    test_call_source = svc.trial_call_source(account)
    return {"items": [svc.number_out(ctx.db, n) for n in rows],
            "test_call_source": test_call_source,
            "test_call_source_error": svc.trial_call_source_error(account) if not test_call_source else None,
            "routing": {"phone_system_connected": bool(account and account.status == "verified" and connections.platform_ready()),
                        "flow_configured": bool(account and account.routing_app_ref)}}


@router.get("/numbers/available", dependencies=[Depends(rate_limit("number_search", 60, 60))])
def available(country: str = Query(default="IN", min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$"),
              number_type: Literal["Landline", "Mobile", "TollFree"] = "Landline",
              region: str | None = Query(default=None, max_length=8),
              contains: str | None = Query(default=None, min_length=2, max_length=20, pattern=r"^\d+$"),
              ctx: WorkspaceContext = Depends(MANAGE)):
    connections.ensure_account(ctx.db, ctx.workspace_id)
    return svc.available(ctx.db, country.upper(), number_type, region=region, contains=contains)


class PurchaseIn(BaseModel):
    number: str = Field(min_length=8, max_length=20)
    country: str = Field(min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$")
    number_type: Literal["Landline", "Mobile", "TollFree"]
    region: str | None = Field(default=None, max_length=8)
    label: str | None = Field(default=None, max_length=120)


@router.post("/numbers/purchase", status_code=201, dependencies=[Depends(rate_limit("number_purchase", 5, 600))])
def purchase(body: PurchaseIn, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    account = connections.ensure_account(ctx.db, ctx.workspace_id)
    if account:
        ctx.db.flush()
    number = svc.purchase(ctx.db, number=body.number, country=body.country.upper(), number_type=body.number_type,
                          region=body.region, label=(body.label or "").strip() or None)
    provider_ref = number.external_ref
    try:
        audit.record(ctx.db, "numbers.purchased", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                     target_type="phone_number", target_id=number.id,
                     details={"number": number.e164, "country": number.country, "currency": number.cost_currency,
                              "purchase_cost": str(number.purchase_cost) if number.purchase_cost is not None else None,
                              "monthly_rental_cost": str(number.monthly_rental_cost) if number.monthly_rental_cost is not None else None},
                     request=request)
        ctx.db.commit()
    except Exception:
        ctx.db.rollback()
        if provider_ref:
            svc.compensate_purchase(provider_ref)
        raise
    return svc.number_out(ctx.db, number)


class NumberIn(BaseModel):
    label: str | None = Field(default=None, max_length=120)


@router.patch("/numbers/{number_id}")
def update(number_id: str, body: NumberIn, ctx: WorkspaceContext = Depends(MANAGE)):
    n = _number(ctx, number_id)
    n.friendly_name = (body.label or "").strip() or None
    ctx.db.commit()
    return svc.number_out(ctx.db, n)


class AssignIn(BaseModel):
    agent_id: str | None = None
    direction: Literal["inbound", "outbound", "both"] = "both"


@router.put("/numbers/{number_id}/agent")
def assign(number_id: str, body: AssignIn, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    n = _number(ctx, number_id)
    agent = None
    if body.agent_id:
        agent = ctx.db.get(Agent, body.agent_id)
        if not agent or agent.workspace_id != ctx.workspace_id:
            raise AppError("Choose one of your agents.", "validation_error", 422, {"fields": {"agent_id": "Choose an agent."}})
        if agent.status != "active":
            raise AppError("Activate the agent before assigning it to a number.", "agent_not_active", 409)
    svc.assign(ctx.db, n, agent, body.direction)
    audit.record(ctx.db, "numbers.agent_assigned", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="phone_number", target_id=n.id,
                 details={"agent_id": agent.id if agent else None, "routing": n.routing_status}, request=request)
    ctx.db.commit()
    return svc.number_out(ctx.db, n)


@router.post("/numbers/{number_id}/sync")
def resync(number_id: str, ctx: WorkspaceContext = Depends(MANAGE)):
    n = _number(ctx, number_id)
    svc.configure_routing(ctx.db, n)
    m = svc.mapping(ctx.db, n)
    n.status = "active" if m and n.routing_status == "ready" else "inactive"
    ctx.db.commit()
    return svc.number_out(ctx.db, n)


@router.delete("/numbers/{number_id}")
def release(number_id: str, request: Request, ctx: WorkspaceContext = Depends(MANAGE)):
    n = _number(ctx, number_id)
    svc.release(ctx.db, n)
    audit.record(ctx.db, "numbers.released", actor_id=ctx.user.id, workspace_id=ctx.workspace_id,
                 target_type="phone_number", target_id=n.id, details={"number": n.e164}, request=request)
    ctx.db.commit()
    return {"message": "Number released from Auralink and returned to the provider."}


