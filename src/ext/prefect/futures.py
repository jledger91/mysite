from prefect.futures import PrefectFuture, wait


def sum_results(futures: list[PrefectFuture[int]], what: str) -> int:
    """
    Waits for every task, raises if any failed, and sums their results.
    `what` names the tasks in the error, e.g. "page batches".
    """

    wait(futures)
    failed = [f for f in futures if not f.state.is_completed()]
    if failed:
        raise RuntimeError(f"{len(failed)} of {len(futures)} {what} failed.")
    return sum(f.result() for f in futures)
