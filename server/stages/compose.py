"""Stage 6: write the spoken sentences and attach each step's pointer (Gemini | mock)."""

import time

from server.gemini.composer import compose
from server.mock.mock_stages import mock_compose


def run(ctx):
    if ctx.mode == "gemini":
        ctx.response = compose(ctx.client, ctx.settings.compose_model, ctx.png, ctx.plan, ctx.pointers, ctx.language)
    else:
        # A short pause so the status pill is readable in mock mode.
        time.sleep(ctx.settings.mock_delay_seconds)
        ctx.response = mock_compose(ctx.plan, ctx.pointers, ctx.language)
    return f"{len(ctx.response['sentences'])} sentence(s)"
