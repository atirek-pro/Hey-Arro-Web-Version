"""Stage 4: plan the answer, not its sentences (Gemini | mock)."""

from server.gemini.planner import plan
from server.mock.mock_stages import mock_plan


def run(ctx):
    if ctx.mode == "gemini":
        ctx.plan = plan(
            ctx.client, ctx.settings.plan_model, ctx.settings.plan_thinking_budget, ctx.image, ctx.png, ctx.selection
        )
    else:
        ctx.plan = mock_plan(ctx.selection, ctx.question, ctx.segments, ctx.is_sample, ctx.size)
    return f"{len(ctx.plan['steps'])} step(s)"
