import pytest
from prefect import flow, task

from ext.prefect.futures import sum_results

pytestmark = pytest.mark.usefixtures("prefect_harness")


@task
def double(n: int) -> int:
    if n < 0:
        raise ValueError(n)
    return n * 2


@flow
def sum_doubles(numbers: list[int]) -> int:
    return sum_results([double.submit(n) for n in numbers], "doublings")


def test_sums_the_results():
    assert sum_doubles([1, 2, 3]) == 12


def test_sums_nothing_to_zero():
    assert sum_doubles([]) == 0


def test_raises_once_every_task_is_done_if_any_failed():
    with pytest.raises(RuntimeError, match="1 of 3 doublings failed."):
        sum_doubles([1, -1, 3])
