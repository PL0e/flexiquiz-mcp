"""Tests run against a fake FlexiQuiz API (httpx.MockTransport) shaped like the official reference examples."""
import json
from urllib.parse import parse_qs

import httpx
import pytest

from flexiquiz_mcp import FlexiQuizClient, FlexiQuizError, build_server, summarize_responses

QUIZ = {"quiz_id": "q1", "name": "Aptitude", "status": "open", "date_created": "2018-05-10 21:06:12"}
RESPONSES = [
    {"response_id": "r1", "quiz_id": "q1", "first_name": "Jane", "last_name": "Jones", "email_address": "jane@example.com",
     "user_name": None, "date_submitted": "2018-10-18 08:36:45", "percentage_score": 100, "grade": "A", "pass": True,
     "duration": 625, "attempt": 1, "status": "submitted"},
    {"response_id": "r2", "quiz_id": "q1", "first_name": "Henry", "last_name": "Patterson", "email_address": "henry@example.com",
     "user_name": "henry@example.com", "date_submitted": "2018-10-21 08:06:59", "percentage_score": 45, "grade": "F",
     "pass": False, "duration": 1200, "attempt": 1, "status": "submitted"},
    {"response_id": "r3", "quiz_id": "q1", "first_name": "Ana", "last_name": "Cruz", "email_address": "ana@example.com",
     "user_name": None, "date_submitted": "2018-10-22 10:00:00", "percentage_score": 70, "grade": "C", "pass": True,
     "duration": 900, "attempt": 2, "status": "submitted"},
    {"response_id": "r4", "quiz_id": "q1", "first_name": "Leo", "last_name": "Reyes", "status": "not_submitted",
     "percentage_score": None, "pass": None},
]


class FakeAPI:
    def __init__(self, fail_first_with_429: int = 0):
        self.calls: list[tuple[str, str, dict]] = []
        self.left_429 = fail_first_with_429

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()} if request.content else {}
        path = request.url.path.removeprefix("/api/v1")
        self.calls.append((request.method, path, body))
        if request.headers.get("X-API-KEY") != "test-key":
            return httpx.Response(403, text="Forbidden")
        if self.left_429:
            self.left_429 -= 1
            return httpx.Response(429, headers={"Retry-After": "0"}, text="Exceeded request rate limit")
        routes = {
            ("GET", "/quizzes"): [QUIZ, {**QUIZ, "quiz_id": "q2", "status": "in_design"}],
            ("GET", "/quizzes/q1"): QUIZ,
            ("GET", "/quizzes/q1/responses"): RESPONSES,
            ("GET", "/users"): [{"user_id": "u1", "user_type": "respondent"}, {"user_id": "u2", "user_type": "administrator"}],
            ("GET", "/groups"): [{"group_id": "g1", "name": "Class A"}],
            ("POST", "/users/find"): {"user_id": "u1"},
            ("POST", "/users"): {"user_id": "u9"},
            ("POST", "/quizzes"): {"quiz_id": "q9"},
        }
        if (request.method, path) in routes:
            return httpx.Response(200, json=routes[(request.method, path)])
        if path == "/quizzes/missing":
            return httpx.Response(404, text="Not Found")
        return httpx.Response(200, json={"message": "200: OK"})


def make(api: FakeAPI) -> FlexiQuizClient:
    return FlexiQuizClient("test-key", base_url="https://www.flexiquiz.com/api/v1", transport=httpx.MockTransport(api),
                           retry_wait=0)


def tool_names(server) -> set[str]:
    return {t.name for t in server._tool_manager.list_tools()} if hasattr(server, "_tool_manager") else set()


async def call(server, name, **args):
    result = await server.call_tool(name, args)
    if getattr(result, "is_error", False) or getattr(result, "isError", False):
        raise AssertionError(result.content[0].text)
    sc = getattr(result, "structured_content", None) or getattr(result, "structuredContent", None)
    if sc is not None:
        return sc.get("result", sc)
    return json.loads(result.content[0].text)


# ------------------------------------------------------------------ client
async def test_sends_api_key_and_form_body():
    api = FakeAPI()
    c = make(api)
    await c.update_quiz("q1", status="closed")
    await c.create_user(user_name="a@b.co", password="secret1", send_welcome_email=True, first_name=None)
    assert api.calls[0] == ("POST", "/quizzes/q1", {"status": "closed"})
    # None fields are dropped, booleans become lowercase strings
    assert api.calls[1] == ("POST", "/users", {"user_name": "a@b.co", "password": "secret1", "send_welcome_email": "true"})


async def test_delete_with_body_for_unassign():
    api = FakeAPI()
    await make(api).unassign_quiz_from_user("u1", "q1")
    assert api.calls[0] == ("DELETE", "/users/u1/quizzes", {"quiz_id": "q1"})


async def test_retries_on_429_then_succeeds():
    api = FakeAPI(fail_first_with_429=2)
    assert (await make(api).get_quiz("q1"))["name"] == "Aptitude"
    assert len(api.calls) == 3


async def test_errors_have_helpful_hints():
    with pytest.raises(FlexiQuizError, match="404.*quiz_id"):
        await make(FakeAPI()).get_quiz("missing")
    bad = FlexiQuizClient("wrong", base_url="https://www.flexiquiz.com/api/v1", transport=httpx.MockTransport(FakeAPI()))
    with pytest.raises(FlexiQuizError, match="403"):
        await bad.list_quizzes()


def test_requires_api_key():
    with pytest.raises(ValueError):
        FlexiQuizClient("")


# ------------------------------------------------------------------ summary logic
def test_summarize_responses():
    s = summarize_responses(RESPONSES)
    assert s["total_responses"] == 4 and s["submitted"] == 3
    assert (s["passed"], s["failed"]) == (2, 1)
    assert s["pass_rate_percent"] == 66.7
    assert s["average_score_percent"] == 71.7
    assert (s["lowest_score_percent"], s["highest_score_percent"]) == (45, 100)
    assert s["average_duration_minutes"] == 15.1
    assert s["grades"] == {"A": 1, "F": 1, "C": 1}
    assert s["by_status"] == {"submitted": 3, "not_submitted": 1}
    assert s["last_submission_utc"] == "2018-10-22 10:00:00"


def test_summarize_empty():
    s = summarize_responses([])
    assert s["pass_rate_percent"] is None and s["average_score_percent"] is None


# ------------------------------------------------------------------ server / tools
async def listed(server) -> set[str]:
    return {t.name for t in await server.list_tools()}


async def test_read_only_by_default():
    names = await listed(build_server(make(FakeAPI())))
    assert {"list_quizzes", "quiz_results_summary", "list_failed_respondents", "account_overview"} <= names
    assert not names & {"create_user", "update_quiz", "delete_quiz", "delete_user"}


async def test_write_and_delete_flags():
    writes = await listed(build_server(make(FakeAPI()), allow_writes=True))
    assert {"create_user", "assign_quiz_to_group", "update_quiz"} <= writes
    assert "delete_quiz" not in writes
    everything = await listed(build_server(make(FakeAPI()), allow_writes=True, allow_deletes=True))
    assert {"delete_quiz", "delete_response", "delete_user"} <= everything
    assert len(everything) == 15 + 11 + 3


async def test_annotations_mark_risk():
    tools = {t.name: t for t in await build_server(make(FakeAPI()), allow_writes=True, allow_deletes=True).list_tools()}
    assert tools["list_quizzes"].annotations.read_only_hint is True
    assert tools["create_user"].annotations.destructive_hint is False
    assert tools["delete_user"].annotations.destructive_hint is True


async def test_quiz_results_summary_tool():
    out = await call(build_server(make(FakeAPI())), "quiz_results_summary", quiz_id="q1")
    assert out["quiz"]["name"] == "Aptitude" and out["failed"] == 1


async def test_failed_respondents_tool():
    server = build_server(make(FakeAPI()))
    failed = await call(server, "list_failed_respondents", quiz_id="q1")
    assert [r["response_id"] for r in failed] == ["r2"]
    under_80 = await call(server, "list_failed_respondents", quiz_id="q1", below_percent=80)
    assert [r["response_id"] for r in under_80] == ["r2", "r3"]


async def test_list_responses_status_filter():
    rows = await call(build_server(make(FakeAPI())), "list_responses", quiz_id="q1", status="not_submitted")
    assert [r["response_id"] for r in rows] == ["r4"]


async def test_account_overview_tool():
    out = await call(build_server(make(FakeAPI())), "account_overview")
    assert out == {"quizzes": 2, "quizzes_by_status": {"open": 1, "in_design": 1}, "users": 2,
                   "users_by_type": {"respondent": 1, "administrator": 1}, "groups": 1}


async def test_api_errors_reach_the_client_with_hint():
    from mcp.server.mcpserver.exceptions import ToolError
    bad = FlexiQuizClient("wrong", base_url="https://www.flexiquiz.com/api/v1", transport=httpx.MockTransport(FakeAPI()))
    # A ToolError (not a generic crash) is what the MCP layer forwards to the AI client with its message.
    with pytest.raises(ToolError, match="403.*Settings > API"):
        await build_server(bad).call_tool("list_quizzes", {})
