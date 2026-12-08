import datetime
import time

import pytest
from prefect import flow
from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import WorkPoolCreate
from prefect.states import Running

from ext.prefect.flow_runs import cancel_superseded_runs, cancel_waiting_runs

pytestmark = pytest.mark.usefixtures("prefect_harness")


@flow
def noop():
    pass


@flow
def superseding():
    return cancel_superseded_runs()


@pytest.fixture
def client():
    with get_client(sync_client=True) as client:
        yield client


@pytest.fixture
def deployment_id(client):
    pool = f"pool-{time.monotonic_ns()}"
    client.create_work_pool(WorkPoolCreate(name=pool, type="process"))
    return client.create_deployment(
        flow_id=client.create_flow(noop), name=pool, work_pool_name=pool
    )


def test_cancels_only_runs_waiting_since_before_the_cutoff(client, deployment_id):
    running, waiting, current = (
        client.create_flow_run_from_deployment(deployment_id) for _ in range(3)
    )
    client.set_flow_run_state(running.id, Running(), force=True)
    time.sleep(0.01)
    cutoff = datetime.datetime.now(datetime.UTC)
    time.sleep(0.01)
    later = client.create_flow_run_from_deployment(deployment_id)

    cancelled = cancel_waiting_runs(
        deployment_id, created_before=cutoff, except_run_id=current.id
    )

    assert cancelled == [waiting.name]
    states = {
        run.name: client.read_flow_run(run.id).state.type.value
        for run in (running, waiting, current, later)
    }
    assert states == {
        running.name: "RUNNING",
        waiting.name: "CANCELLED",
        current.name: "SCHEDULED",
        later.name: "SCHEDULED",
    }


def test_does_nothing_outside_a_deployment_run():
    assert superseding() == []
