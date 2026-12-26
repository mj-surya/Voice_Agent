"""Backend-enforced tenant isolation.

Every query issued through a Session bound to a workspace is automatically filtered by
`workspace_id` for all TenantScoped models (via `with_loader_criteria`), and every new
TenantScoped row is stamped with — and checked against — the bound workspace on flush.
A route can therefore never read or write another tenant's rows by forgetting a filter.
"""
from sqlalchemy import event, text
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app.models.base import TenantScoped

TENANT_KEY = "workspace_id"


class CrossTenantWrite(Exception):
    pass


def bind_workspace(db: Session, workspace_id: str) -> None:
    db.info[TENANT_KEY] = workspace_id
    _set_database_scope(db, workspace_id)


def bind_admin(db: Session) -> None:
    """Explicitly opt a trusted platform operation into the RLS administrator policy."""
    db.info[TENANT_KEY] = "*"
    _set_database_scope(db, "*")


def _set_database_scope(db: Session, workspace_id: str) -> None:
    bind = db.get_bind()
    if bind.dialect.name == "postgresql" and db.in_transaction():
        db.connection().execute(text("SELECT set_config('auralink.workspace_id', :workspace_id, true)"),
                                {"workspace_id": workspace_id})


def current_workspace(db: Session) -> str | None:
    return db.info.get(TENANT_KEY)


@event.listens_for(Session, "do_orm_execute")
def _scope_queries(state: ORMExecuteState) -> None:
    wid = state.session.info.get(TENANT_KEY)
    if not wid or wid == "*" or not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get("skip_tenant_filter"):
        return
    state.statement = state.statement.options(
        with_loader_criteria(TenantScoped, lambda cls: cls.workspace_id == wid, include_aliases=True)
    )


@event.listens_for(Session, "before_flush")
def _stamp_and_guard(session: Session, flush_context, instances) -> None:
    wid = session.info.get(TENANT_KEY)
    if not wid or wid == "*":
        return
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, TenantScoped):
            if obj.workspace_id is None and obj in session.new:
                obj.workspace_id = wid
            elif obj.workspace_id != wid:
                raise CrossTenantWrite(f"Refusing to write {type(obj).__name__} for another workspace")


@event.listens_for(Session, "after_begin")
def _apply_database_scope(session: Session, transaction, connection) -> None:
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT set_config('auralink.workspace_id', :workspace_id, true)"),
                           {"workspace_id": session.info.get(TENANT_KEY, "")})
