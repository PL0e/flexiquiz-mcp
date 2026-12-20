# FlexiQuiz MCP Server

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-server-000000?style=flat-square)
![Tests](https://img.shields.io/github/actions/workflow/status/PL0e/flexiquiz-mcp/tests.yml?style=flat-square&label=tests)
![License](https://img.shields.io/github/license/PL0e/flexiquiz-mcp?style=flat-square)

An [MCP](https://modelcontextprotocol.io) server for **[FlexiQuiz](https://www.flexiquiz.com)**, the online quiz and exam platform. Connect it to Claude (or any MCP client) and ask things like:

> *"How did the TMC Practice Exam go this week? Who failed?"*
> *"List everyone who scored under 70% on the ABG quiz, lowest first."*
> *"Show me Henry's answers on his last attempt."*
> *"Create a respondent account for jane@example.com, assign her the RTE Practice Exam and email her the login."* (write mode)

It wraps the full [FlexiQuiz REST API v1](https://www.flexiquiz.com/Help/api/reference) (quizzes, responses, users, groups) and adds summary tools so the AI doesn't have to crunch raw response lists.

## Tools

**Read (always on)**

| Tool | What it does |
|---|---|
| `list_quizzes` | All quizzes with id, name, status (`in_design`, `open`, `closed`), created date |
| `get_quiz` | One quiz |
| `list_responses` | Attempts for a quiz: name, email, score, %, grade, pass, duration, date. Optional status filter |
| `get_response` | One attempt |
| `get_response_questions` | Every question and answer in one attempt |
| `get_uploaded_file_info` | Type and size of a file a respondent uploaded |
| `list_users` / `get_user` / `find_user` | Users, or look up a user_id by user name or email |
| `list_user_quizzes` | Quizzes assigned to a user |
| `list_groups` / `list_quiz_groups` | Groups, and the groups a quiz is assigned to |
| **`quiz_results_summary`** | Pass rate, average/lowest/highest score, grade counts, average time, first/last submission, in one call |
| **`list_failed_respondents`** | Failed attempts (or those under a % you choose), lowest score first, for follow-up or retake emails |
| **`account_overview`** | Quizzes by status, users by type, number of groups |

**Write** (only when `FLEXIQUIZ_ALLOW_WRITES=1`): `create_quiz`, `update_quiz` (rename, open/close), `copy_quiz`, `create_user`, `update_user` (including suspend), `assign_quiz_to_user`, `unassign_quiz_from_user`, `assign_user_to_group`, `unassign_user_from_group`, `assign_quiz_to_group`, `unassign_quiz_from_group`

**Delete** (only when `FLEXIQUIZ_ALLOW_DELETES=1`): `delete_quiz`, `delete_response`, `delete_user`

Every tool carries MCP annotations (`read_only_hint` / `destructive_hint`), so clients like Claude ask before running anything that changes or deletes data.

## Setup

### 1. Get a FlexiQuiz API key
Log in to FlexiQuiz → **Settings → API → Create Key**. Only the user who originally created the FlexiQuiz account can see this screen.

### 2. Install
```bash
pip install git+https://github.com/PL0e/flexiquiz-mcp.git
```
or with [uv](https://docs.astral.sh/uv/) (no install needed):
```bash
uvx --from git+https://github.com/PL0e/flexiquiz-mcp.git flexiquiz-mcp
```

### 3. Connect it

**Claude Code**
```bash
claude mcp add flexiquiz -e FLEXIQUIZ_API_KEY=your-key -- uvx --from git+https://github.com/PL0e/flexiquiz-mcp.git flexiquiz-mcp
```

**Claude Desktop** (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "flexiquiz": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/PL0e/flexiquiz-mcp.git", "flexiquiz-mcp"],
      "env": {
        "FLEXIQUIZ_API_KEY": "your-key",
        "FLEXIQUIZ_ALLOW_WRITES": "0",
        "FLEXIQUIZ_ALLOW_DELETES": "0"
      }
    }
  }
}
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `FLEXIQUIZ_API_KEY` | (required) | Your FlexiQuiz API key |
| `FLEXIQUIZ_ALLOW_WRITES` | off | `1` exposes create / update / assign tools |
| `FLEXIQUIZ_ALLOW_DELETES` | off | `1` exposes delete tools (separate on purpose) |

## Good to know
- **Rate limits:** FlexiQuiz allows 60 requests per minute and 2,000 per hour per key. The client waits and retries automatically when it gets HTTP 429.
- **Wrong key?** FlexiQuiz answers an invalid key with HTTP 400 (not 403); the error message says so.
- **Dates** are UTC, `yyyy-MM-dd hh:mm:ss`, exactly as FlexiQuiz returns them.
- **Privacy:** responses include respondent names and emails. The server only passes them to your AI client; nothing is stored or sent anywhere else. Every API call also appears in FlexiQuiz's own API log (last 1,000 requests).
- **Your key stays local:** it is read from the environment and only sent to `www.flexiquiz.com` in the `X-API-KEY` header.

## Development
```bash
git clone https://github.com/PL0e/flexiquiz-mcp.git && cd flexiquiz-mcp
python -m venv .venv && .venv/bin/pip install -e ".[dev]"   # Windows: .venv\Scripts\pip
pytest
```
Tests run against a fake FlexiQuiz API built from the official reference examples, so no account or key is needed.
`python scripts/smoke_stdio.py` starts the real server over stdio, connects an MCP client, lists the tools and makes one call with a fake key.

## License
[MIT](LICENSE). Not affiliated with or endorsed by FlexiQuiz / NextSpark Pty Ltd.
