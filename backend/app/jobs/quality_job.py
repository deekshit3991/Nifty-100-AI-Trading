from ..core.db import session_scope
from ..quality import run_checks
from . import enqueue


def run(ctx):
    with session_scope() as s:
        ctx.details["issues"] = run_checks(s)
        for name in ("regime", "screen", "wide"):  # all need the marks made above
            enqueue(s, name, "follow-up")
