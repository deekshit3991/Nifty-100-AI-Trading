from ..core.db import session_scope
from ..quality import run_checks


def run(ctx):
    with session_scope() as s:
        ctx.details["issues"] = run_checks(s)
