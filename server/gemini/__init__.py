"""Gemini stages ported from HeyArro v0.1 (``app/refinement``, ``app/planner``,
``app/grounding``, ``app/final_response``).

The prompts, response schemas and the clean-up of model output are ported from
the original. The Qt workers and the JSON files on disk are gone: every stage
here takes plain dicts and returns plain dicts, so nothing outlives a request.
"""
