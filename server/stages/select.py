"""Stage 3: categorise the question and pick the relevant segments (Gemini | mock)."""

from server.gemini.selector import select
from server.mock.mock_stages import mock_select
from server.stages.segment import public_segments


def run(ctx):
    if ctx.mode == "gemini":
        ctx.selection = select(
            ctx.client, ctx.settings.select_model, ctx.png, public_segments(ctx.segments), ctx.question
        )
    else:
        ctx.selection = mock_select(ctx.question, ctx.segments, ctx.is_sample)
    return f"{ctx.selection['response_category']}, {ctx.selection['selected_count']} segment(s)"
