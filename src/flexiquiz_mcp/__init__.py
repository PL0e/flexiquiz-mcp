"""MCP server for FlexiQuiz."""
from .client import FlexiQuizClient, FlexiQuizError
from .server import build_server, summarize_responses

__all__ = ["FlexiQuizClient", "FlexiQuizError", "build_server", "summarize_responses"]
__version__ = "0.1.0"
