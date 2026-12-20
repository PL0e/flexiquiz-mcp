"""FlexiQuiz MCP server: quizzes, responses, users and groups for AI assistants.

Environment variables
  FLEXIQUIZ_API_KEY        required. Settings > API in FlexiQuiz (only the account creator can make one).
  FLEXIQUIZ_ALLOW_WRITES   "1" to expose tools that create, update, assign and unassign. Off by default.
  FLEXIQUIZ_ALLOW_DELETES  "1" to also expose delete tools (quizzes, responses, users). Off by default.
"""
from __future__ import annotations

import os
from statistics import mean
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .client import FlexiQuizClient

READ = ToolAnnotations(read_only_hint=True, open_world_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True)
DELETE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)

INSTRUCTIONS = """Tools for a FlexiQuiz account (online quizzes and exams).
Typical flow: list_quizzes -> pick a quiz_id -> quiz_results_summary or list_responses -> get_response_questions for one attempt.
Dates are UTC. percentage_score is 0-100. Response status is not_started, not_submitted or submitted.
Respondent names and emails are personal data: only show what the user asked for."""


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def summarize_responses(responses: list[dict[str, Any]]) -> dict[str, Any]:
    """Pass rate, score stats, grade counts and timing for a list of FlexiQuiz responses."""
    submitted = [r for r in responses if r.get("status") == "submitted"]
    scores = [float(r["percentage_score"]) for r in submitted if r.get("percentage_score") is not None]
    durations = [float(r["duration"]) for r in submitted if r.get("duration")]
    passed = [r for r in submitted if r.get("pass") is True]
    failed = [r for r in submitted if r.get("pass") is False]
    grades: dict[str, int] = {}
    for r in submitted:
        if r.get("grade"):
            grades[r["grade"]] = grades.get(r["grade"], 0) + 1
    status_counts: dict[str, int] = {}
    for r in responses:
        status_counts[r.get("status", "unknown")] = status_counts.get(r.get("status", "unknown"), 0) + 1
    dates = sorted(r["date_submitted"] for r in submitted if r.get("date_submitted"))
    graded = len(passed) + len(failed)
    return {
        "total_responses": len(responses),
        "by_status": status_counts,
        "submitted": len(submitted),
        "passed": len(passed),
        "failed": len(failed),
        "pass_rate_percent": round(100 * len(passed) / graded, 1) if graded else None,
        "average_score_percent": round(mean(scores), 1) if scores else None,
        "lowest_score_percent": min(scores) if scores else None,
        "highest_score_percent": max(scores) if scores else None,
        "average_duration_minutes": round(mean(durations) / 60, 1) if durations else None,
        "grades": grades,
        "first_submission_utc": dates[0] if dates else None,
        "last_submission_utc": dates[-1] if dates else None,
    }


def build_server(
    client: FlexiQuizClient,
    *,
    allow_writes: bool = False,
    allow_deletes: bool = False,
) -> MCPServer:
    mcp = MCPServer(name="flexiquiz", instructions=INSTRUCTIONS, version="0.1.0")

    # ---------------------------------------------------------------- read tools
    @mcp.tool(annotations=READ)
    async def list_quizzes() -> list[dict]:
        """List every quiz in the account with quiz_id, name, status (in_design, open, closed) and date_created."""
        return await client.list_quizzes()

    @mcp.tool(annotations=READ)
    async def get_quiz(quiz_id: str) -> dict:
        """Get one quiz by quiz_id."""
        return await client.get_quiz(quiz_id)

    @mcp.tool(annotations=READ)
    async def list_responses(quiz_id: str, status: Literal["any", "submitted", "not_submitted", "not_started"] = "any") -> list[dict]:
        """List responses (attempts) to a quiz: respondent name/email, score, percentage_score, grade, pass, duration (seconds), date_submitted, attempt and registration fields. Optionally filter by status."""
        rows = await client.list_responses(quiz_id)
        return rows if status == "any" else [r for r in rows if r.get("status") == status]

    @mcp.tool(annotations=READ)
    async def get_response(quiz_id: str, response_id: str) -> dict:
        """Get one response (attempt) to a quiz."""
        return await client.get_response(quiz_id, response_id)

    @mcp.tool(annotations=READ)
    async def get_response_questions(quiz_id: str, response_id: str) -> Any:
        """Get every question and the respondent's answers for one response, including any uploaded file ids."""
        return await client.get_response_questions(quiz_id, response_id)

    @mcp.tool(annotations=READ)
    async def get_uploaded_file_info(quiz_id: str, response_id: str, file_id: str) -> dict:
        """Check a file a respondent uploaded (file_id comes from get_response_questions). Returns its content type and size."""
        return await client.get_uploaded_file_info(quiz_id, response_id, file_id)

    @mcp.tool(annotations=READ)
    async def list_users() -> list[dict]:
        """List all users (respondents, trainers, administrators) in the account."""
        return await client.list_users()

    @mcp.tool(annotations=READ)
    async def get_user(user_id: str) -> dict:
        """Get one user by user_id."""
        return await client.get_user(user_id)

    @mcp.tool(annotations=READ)
    async def find_user(user_name: str) -> dict:
        """Find a user's user_id from their user_name (often an email address)."""
        return await client.find_user(user_name)

    @mcp.tool(annotations=READ)
    async def list_user_quizzes(user_id: str) -> list[dict]:
        """List the quizzes assigned to a user."""
        return await client.list_user_quizzes(user_id)

    @mcp.tool(annotations=READ)
    async def list_groups() -> list[dict]:
        """List all user groups in the account."""
        return await client.list_groups()

    @mcp.tool(annotations=READ)
    async def list_quiz_groups(quiz_id: str) -> list[dict]:
        """List the groups a quiz is assigned to."""
        return await client.list_quiz_groups(quiz_id)

    # ---------------------------------------------------------------- insight tools
    @mcp.tool(annotations=READ)
    async def quiz_results_summary(quiz_id: str) -> dict:
        """Summarize a quiz's results in one call: submissions, pass/fail counts, pass rate, average/lowest/highest score, grade counts, average time taken and first/last submission dates."""
        quiz = await client.get_quiz(quiz_id)
        return {"quiz": quiz, **summarize_responses(await client.list_responses(quiz_id))}

    @mcp.tool(annotations=READ)
    async def list_failed_respondents(quiz_id: str, below_percent: float | None = None) -> list[dict]:
        """List submitted attempts that failed (pass is false), or, if below_percent is given, that scored under that percentage. Sorted lowest score first. Useful for follow-up or retake emails."""
        rows = [r for r in await client.list_responses(quiz_id) if r.get("status") == "submitted"]
        if below_percent is None:
            rows = [r for r in rows if r.get("pass") is False]
        else:
            rows = [r for r in rows if float(r.get("percentage_score") or 0) < below_percent]
        keep = ("response_id", "first_name", "last_name", "email_address", "user_name", "percentage_score",
                "grade", "attempt", "date_submitted")
        return sorted(({k: r.get(k) for k in keep} for r in rows), key=lambda r: float(r["percentage_score"] or 0))

    @mcp.tool(annotations=READ)
    async def account_overview() -> dict:
        """Count quizzes by status, users by type and groups, for a quick picture of the account."""
        quizzes, users, groups = await client.list_quizzes(), await client.list_users(), await client.list_groups()
        q: dict[str, int] = {}
        for x in quizzes:
            q[x.get("status", "unknown")] = q.get(x.get("status", "unknown"), 0) + 1
        u: dict[str, int] = {}
        for x in users:
            u[x.get("user_type", "unknown")] = u.get(x.get("user_type", "unknown"), 0) + 1
        return {"quizzes": len(quizzes), "quizzes_by_status": q, "users": len(users), "users_by_type": u,
                "groups": len(groups)}

    # ---------------------------------------------------------------- write tools (opt-in)
    if allow_writes:
        @mcp.tool(annotations=WRITE)
        async def create_quiz(name: str) -> dict:
            """Create a new, empty quiz. Returns its quiz_id."""
            return await client.create_quiz(name)

        @mcp.tool(annotations=WRITE)
        async def update_quiz(quiz_id: str, name: str | None = None, status: Literal["open", "closed"] | None = None) -> dict:
            """Rename a quiz and/or open or close it. Only the fields you pass change."""
            return await client.update_quiz(quiz_id, name=name, status=status)

        @mcp.tool(annotations=WRITE)
        async def copy_quiz(quiz_id: str, name: str | None = None) -> dict:
            """Copy a quiz, optionally with a new name. Returns the new quiz_id."""
            return await client.copy_quiz(quiz_id, name)

        @mcp.tool(annotations=WRITE)
        async def create_user(
            user_name: str,
            password: str,
            user_type: Literal["respondent", "trainer", "administrator"] = "respondent",
            email_address: str | None = None,
            first_name: str | None = None,
            last_name: str | None = None,
            send_welcome_email: bool = False,
            suspended: bool = False,
            manage_users: bool = False,
            manage_groups: bool = False,
            edit_quizzes: bool = False,
        ) -> dict:
            """Create a user who can log in to take assigned quizzes. password needs 6+ characters. send_welcome_email emails the login details (user_name or email_address must be an email). manage_users/manage_groups/edit_quizzes only apply to trainers and administrators."""
            return await client.create_user(
                user_name=user_name, password=password, user_type=user_type, email_address=email_address,
                first_name=first_name, last_name=last_name, send_welcome_email=send_welcome_email,
                suspended=suspended, manage_users=manage_users, manage_groups=manage_groups,
                edit_quizzes=edit_quizzes)

        @mcp.tool(annotations=WRITE)
        async def update_user(
            user_id: str,
            user_name: str | None = None,
            password: str | None = None,
            user_type: Literal["respondent", "trainer", "administrator"] | None = None,
            email_address: str | None = None,
            first_name: str | None = None,
            last_name: str | None = None,
            suspended: bool | None = None,
            manage_users: bool | None = None,
            manage_groups: bool | None = None,
            edit_quizzes: bool | None = None,
        ) -> dict:
            """Update a user. Only the fields you pass change; set suspended=true to block their login."""
            return await client.update_user(
                user_id, user_name=user_name, password=password, user_type=user_type, email_address=email_address,
                first_name=first_name, last_name=last_name, suspended=suspended, manage_users=manage_users,
                manage_groups=manage_groups, edit_quizzes=edit_quizzes)

        @mcp.tool(annotations=WRITE)
        async def assign_quiz_to_user(user_id: str, quiz_id: str) -> dict:
            """Give a user access to a quiz."""
            return await client.assign_quiz_to_user(user_id, quiz_id)

        @mcp.tool(annotations=WRITE)
        async def unassign_quiz_from_user(user_id: str, quiz_id: str) -> dict:
            """Remove a user's access to a quiz (their past responses stay)."""
            return await client.unassign_quiz_from_user(user_id, quiz_id)

        @mcp.tool(annotations=WRITE)
        async def assign_user_to_group(user_id: str, group_id: str) -> dict:
            """Add a user to a group."""
            return await client.assign_user_to_group(user_id, group_id)

        @mcp.tool(annotations=WRITE)
        async def unassign_user_from_group(user_id: str, group_id: str) -> dict:
            """Remove a user from a group."""
            return await client.unassign_user_from_group(user_id, group_id)

        @mcp.tool(annotations=WRITE)
        async def assign_quiz_to_group(quiz_id: str, group_id: str) -> dict:
            """Give every member of a group access to a quiz."""
            return await client.assign_quiz_to_group(quiz_id, group_id)

        @mcp.tool(annotations=WRITE)
        async def unassign_quiz_from_group(quiz_id: str, group_id: str) -> dict:
            """Remove a group's access to a quiz."""
            return await client.unassign_quiz_from_group(quiz_id, group_id)

    # ---------------------------------------------------------------- delete tools (opt-in, separate flag)
    if allow_deletes:
        @mcp.tool(annotations=DELETE)
        async def delete_quiz(quiz_id: str) -> dict:
            """Permanently delete a quiz. Cannot be undone; confirm with the user first."""
            return await client.delete_quiz(quiz_id)

        @mcp.tool(annotations=DELETE)
        async def delete_response(quiz_id: str, response_id: str) -> dict:
            """Permanently delete one response (attempt). Cannot be undone; confirm with the user first."""
            return await client.delete_response(quiz_id, response_id)

        @mcp.tool(annotations=DELETE)
        async def delete_user(user_id: str) -> dict:
            """Permanently delete a user. Cannot be undone; confirm with the user first."""
            return await client.delete_user(user_id)

    return mcp


def main() -> None:
    client = FlexiQuizClient(os.environ.get("FLEXIQUIZ_API_KEY", ""))
    server = build_server(
        client,
        allow_writes=_flag("FLEXIQUIZ_ALLOW_WRITES"),
        allow_deletes=_flag("FLEXIQUIZ_ALLOW_DELETES"),
    )
    server.run("stdio")


if __name__ == "__main__":
    main()
