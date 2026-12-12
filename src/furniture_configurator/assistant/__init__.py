"""Design assistant: Claude designs furniture through the configurator's own tools.

Needs the `api` extra (anthropic SDK) and Claude API credentials on the server
(`ant auth login`, or ANTHROPIC_API_KEY). The model is FC_MODEL (default claude-opus-5-5).
"""
from .agent import Assistant, status

__all__ = ["Assistant", "status"]
