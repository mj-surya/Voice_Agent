from fastapi import APIRouter, Depends

from app.api.deps import WorkspaceContext, require_permission
from app.core.errors import AppError
from app.integrations.capabilities import registry
from app.services import connections

router = APIRouter(tags=["connections"])


@router.get("/capabilities")
def capabilities(_: WorkspaceContext = Depends(require_permission("agents.view"))):
    return registry()


@router.get("/connections/phone-system")
def phone_system(ctx: WorkspaceContext = Depends(require_permission("numbers.view"))):
    account = connections.ensure_account(ctx.db, ctx.workspace_id)
    if account:
        ctx.db.commit()
    return {"account": connections.account_out(account),
            "platform_configured": connections.platform_ready()}


@router.post("/connections/phone-system/recheck")
def recheck(ctx: WorkspaceContext = Depends(require_permission("connections.manage"))):
    account = connections.ensure_account(ctx.db, ctx.workspace_id)
    if not account:
        raise AppError("Auralink phone service is not configured yet.", "phone_service_unavailable", 503)
    connections.recheck(ctx.db, account)
    ctx.db.commit()
    return {"account": connections.account_out(account), "platform_configured": connections.platform_ready()}
