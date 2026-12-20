"""Thin async client for the FlexiQuiz REST API v1.

Reference: https://www.flexiquiz.com/Help/api/reference
- Auth: header ``X-API-KEY``.
- POST bodies are ``application/x-www-form-urlencoded``.
- Rate limits: 60 requests/minute and 2000/hour per key (HTTP 429 when exceeded).
- Dates are UTC, formatted ``yyyy-MM-dd hh:mm:ss``.
"""
from __future__ import annotations

import asyncio
from typing import Any

import httpx
from mcp.server.mcpserver.exceptions import ToolError

BASE_URL = "https://www.flexiquiz.com/api/v1"
ERROR_HINTS = {
    400: "Bad request: check the parameters. FlexiQuiz also returns 400 for an invalid API key, so check FLEXIQUIZ_API_KEY (Settings > API).",
    403: "Forbidden: the API key is missing, wrong, or was rolled. Create or roll a key under Settings > API.",
    404: "Not found: check the quiz_id / response_id / user_id / group_id.",
    422: "Unprocessable entity: FlexiQuiz rejected a value (for example a password under 6 characters or a duplicate user_name).",
    429: "Rate limit exceeded (60/minute, 2000/hour). Wait and try again.",
    500: "FlexiQuiz server error. Try again later.",
}


class FlexiQuizError(ToolError):
    """An API call failed. ``status`` is the HTTP status code.

    Subclassing ToolError makes the MCP server show this message (with its hint) to the AI client
    instead of a generic "Error executing tool"."""

    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(f"FlexiQuiz API error {status}: {message}")


def _form(data: dict[str, Any] | None) -> dict[str, str] | None:
    """Drop None values and turn booleans into the lowercase strings FlexiQuiz expects."""
    if data is None:
        return None
    out: dict[str, str] = {}
    for key, value in data.items():
        if value is None:
            continue
        out[key] = ("true" if value else "false") if isinstance(value, bool) else str(value)
    return out


class FlexiQuizClient:
    def __init__(
        self,
        api_key: str,
        base_url: str = BASE_URL,
        *,
        max_retries: int = 3,
        retry_wait: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 30.0,
    ):
        if not api_key:
            raise ValueError("A FlexiQuiz API key is required (set FLEXIQUIZ_API_KEY).")
        self.max_retries = max_retries
        self.retry_wait = retry_wait
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"X-API-KEY": api_key, "Accept": "application/json", "User-Agent": "flexiquiz-mcp"},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(self, method: str, path: str, data: dict[str, Any] | None = None) -> Any:
        """Call the API. Retries 429 responses with a growing wait; raises FlexiQuizError otherwise."""
        attempt = 0
        while True:
            resp = await self._http.request(method, path, data=_form(data))
            if resp.status_code == 429 and attempt < self.max_retries:
                attempt += 1
                wait = float(resp.headers.get("Retry-After", self.retry_wait * attempt))
                await asyncio.sleep(wait)
                continue
            if resp.status_code >= 400:
                detail = ERROR_HINTS.get(resp.status_code, "")
                body = resp.text.strip()[:300]
                raise FlexiQuizError(resp.status_code, f"{detail} {body}".strip())
            if not resp.content:
                return {"message": f"{resp.status_code}: OK"}
            if "json" in resp.headers.get("content-type", ""):
                return resp.json()
            return {"content_type": resp.headers.get("content-type", ""), "size_bytes": len(resp.content)}

    # ---- quizzes -------------------------------------------------------------------------
    async def list_quizzes(self):
        return await self.request("GET", "/quizzes")

    async def get_quiz(self, quiz_id: str):
        return await self.request("GET", f"/quizzes/{quiz_id}")

    async def create_quiz(self, name: str):
        return await self.request("POST", "/quizzes", {"name": name})

    async def update_quiz(self, quiz_id: str, name: str | None = None, status: str | None = None):
        return await self.request("POST", f"/quizzes/{quiz_id}", {"name": name, "status": status})

    async def delete_quiz(self, quiz_id: str):
        return await self.request("DELETE", f"/quizzes/{quiz_id}")

    async def copy_quiz(self, quiz_id: str, name: str | None = None):
        return await self.request("POST", f"/quizzes/{quiz_id}/copy", {"name": name})

    # ---- responses -----------------------------------------------------------------------
    async def list_responses(self, quiz_id: str):
        return await self.request("GET", f"/quizzes/{quiz_id}/responses")

    async def get_response(self, quiz_id: str, response_id: str):
        return await self.request("GET", f"/quizzes/{quiz_id}/responses/{response_id}")

    async def delete_response(self, quiz_id: str, response_id: str):
        return await self.request("DELETE", f"/quizzes/{quiz_id}/responses/{response_id}")

    async def get_response_questions(self, quiz_id: str, response_id: str):
        return await self.request("GET", f"/quizzes/{quiz_id}/responses/{response_id}/questions")

    async def get_uploaded_file_info(self, quiz_id: str, response_id: str, file_id: str):
        return await self.request("GET", f"/quizzes/{quiz_id}/responses/{response_id}/files/{file_id}")

    # ---- users ---------------------------------------------------------------------------
    async def list_users(self):
        return await self.request("GET", "/users")

    async def get_user(self, user_id: str):
        return await self.request("GET", f"/users/{user_id}")

    async def find_user(self, user_name: str):
        return await self.request("POST", "/users/find", {"user_name": user_name})

    async def create_user(self, **fields):
        return await self.request("POST", "/users", fields)

    async def update_user(self, user_id: str, **fields):
        return await self.request("POST", f"/users/{user_id}", fields)

    async def delete_user(self, user_id: str):
        return await self.request("DELETE", f"/users/{user_id}")

    async def list_user_quizzes(self, user_id: str):
        return await self.request("GET", f"/users/{user_id}/quizzes")

    async def assign_quiz_to_user(self, user_id: str, quiz_id: str):
        return await self.request("POST", f"/users/{user_id}/quizzes", {"quiz_id": quiz_id})

    async def unassign_quiz_from_user(self, user_id: str, quiz_id: str):
        return await self.request("DELETE", f"/users/{user_id}/quizzes", {"quiz_id": quiz_id})

    # ---- groups --------------------------------------------------------------------------
    async def list_groups(self):
        return await self.request("GET", "/groups")

    async def assign_user_to_group(self, user_id: str, group_id: str):
        return await self.request("POST", f"/users/{user_id}/groups", {"group_id": group_id})

    async def unassign_user_from_group(self, user_id: str, group_id: str):
        return await self.request("DELETE", f"/users/{user_id}/groups", {"group_id": group_id})

    async def list_quiz_groups(self, quiz_id: str):
        return await self.request("GET", f"/quizzes/{quiz_id}/groups")

    async def assign_quiz_to_group(self, quiz_id: str, group_id: str):
        return await self.request("POST", f"/quizzes/{quiz_id}/groups", {"group_id": group_id})

    async def unassign_quiz_from_group(self, quiz_id: str, group_id: str):
        return await self.request("DELETE", f"/quizzes/{quiz_id}/groups", {"group_id": group_id})
