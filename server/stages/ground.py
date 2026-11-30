"""Stage 5: find each step's target on the screenshot (Gemini | mock)."""

from server.gemini.grounder import ground
from server.mock.mock_stages import mock_ground


def run(ctx):
    if ctx.mode == "gemini":
        ctx.pointers = ground(ctx.client, ctx.settings.ground_model, ctx.image, ctx.plan)
    else:
        ctx.pointers = mock_ground(ctx.plan)
    return f"{ctx.pointers['located']} of {ctx.pointers['total']} located"
