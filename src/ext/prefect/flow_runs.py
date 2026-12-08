import datetime
from uuid import UUID

from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import (
    FlowRunFilter,
    FlowRunFilterDeploymentId,
    FlowRunFilterState,
    FlowRunFilterStateType,
)
from prefect.client.schemas.objects import StateType
from prefect.context import FlowRunContext
from prefect.states import Cancelled


def cancel_waiting_runs(
    deployment_id: UUID,
    *,
    created_before: datetime.datetime,
    except_run_id: UUID | None = None,
) -> list[str]:
    """
    Cancels the deployment's runs that are still waiting to start (scheduled,
    or awaiting a concurrency slot) and were created before `created_before`.
    Returns their names.
    """

    with get_client(sync_client=True) as client:
        waiting = client.read_flow_runs(
            flow_run_filter=FlowRunFilter(
                deployment_id=FlowRunFilterDeploymentId(any_=[deployment_id]),
                state=FlowRunFilterState(
                    type=FlowRunFilterStateType(any_=[StateType.SCHEDULED])
                ),
            )
        )
        cancelled = []
        for run in waiting:
            if run.id == except_run_id or run.created >= created_before:
                continue
            message = "Superseded by a later run that covers its work."
            result = client.set_flow_run_state(run.id, Cancelled(message=message))
            if result.state and result.state.is_cancelled():
                cancelled.append(run.name)
        return cancelled


def cancel_superseded_runs() -> list[str]:
    """
    For a flow run from a deployment, cancels the deployment's other runs
    still waiting to start that were created before this one started. Use
    it in flows where each run does all the work outstanding when it
    starts, so runs queued before then have nothing left to do. Returns
    their names; outside a deployment run, does nothing.
    """

    context = FlowRunContext.get()
    if not context or not context.flow_run or not context.flow_run.deployment_id:
        return []

    return cancel_waiting_runs(
        context.flow_run.deployment_id,
        created_before=datetime.datetime.now(datetime.UTC),
        except_run_id=context.flow_run.id,
    )
