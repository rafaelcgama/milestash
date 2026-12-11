from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from milestash.models import SyncStatus
from milestash.providers import all_providers
from milestash.services import accounts
from milestash.services.dashboard import summarize_accounts
from milestash.services.refresh import can_fetch

from ..deps import CsrfProtected, CurrentUser, DbSession
from ..templating import flash, templates
from .about import can_self_update, check_in_background, outside_applications

router = APIRouter()


@router.get("/")
def dashboard(request: Request, db: DbSession, user: CurrentUser):
    state = request.app.state
    if state.settings.auto_fetch and not state.refreshed_on_open:
        # Fresh balances every time the app opens.
        state.refreshed_on_open = True
        state.refresher.forget_other_browsers(accounts.all_account_ids(db))
        state.refresher.refresh_all(db, user.id)
        check_in_background(request.app)
    summaries = summarize_accounts(db, user.id)
    can_refresh = state.settings.auto_fetch and any(can_fetch(s.account) for s in summaries)
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "user": user,
            "summaries": summaries,
            "can_refresh": can_refresh,
            "available_update": getattr(state, "available_update", None),
            "can_install": can_self_update(request),
            "runs_from": outside_applications(request),
            "program_names": _either([provider.name for provider in all_providers()]),
        },
    )


def _either(names: list[str]) -> str:
    """Names joined the way a sentence lists them: "A, B or C"."""
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} or {names[-1]}"


@router.post("/refresh", dependencies=[CsrfProtected])
def refresh_now(request: Request, db: DbSession, user: CurrentUser):
    refresher = request.app.state.refresher
    if request.app.state.settings.auto_fetch:
        refresher.refresh_all(db, user.id)
        rejected = [a.label for a in accounts.list_accounts(db, user.id) if a.sync_status == SyncStatus.LOGIN_REJECTED]
        if rejected:
            names = ", ".join(rejected)
            flash(request, f"Skipped {names}: the site didn't take the saved login. Click Sign in to sign in once.")
    return RedirectResponse("/", status_code=303)
