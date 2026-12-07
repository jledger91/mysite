from contextlib import contextmanager

from django.db import close_old_connections


@contextmanager
def fresh_connections():
    """
    Closes stale or broken database connections before and after the block.

    Django does this around each request, but nothing does it for work
    outside the request cycle, such as Prefect tasks on worker threads, so
    a long-lived worker would otherwise reuse a connection the database has
    since dropped.
    """

    close_old_connections()
    try:
        yield
    finally:
        close_old_connections()
