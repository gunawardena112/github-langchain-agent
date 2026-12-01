# GitHub LangChain AI Agent

A terminal-based GitHub assistant built with Python, LangChain, OpenAI, and
GitHub's hosted Remote MCP server.

## Features

The agent discovers the GitHub MCP tools at runtime. Depending on the tools
made available to your account/token, it can help with:

- Listing repositories and branches
- Reading repository files and README content
- Creating branches
- Creating or updating files / pushing changes
- Creating pull requests

The available tool set is determined by the GitHub MCP server and your token's
permissions. Ask the agent what it can do if a requested operation is unavailable.

## Requirements

- Python 3.10+
- An OpenAI API key
- A GitHub Personal Access Token (PAT)
- Network access to `https://api.githubcopilot.com/mcp/`

## Setup (macOS / Linux)

```bash
cd github_langchain_agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Open `.env` and add your real `OPENAI_API_KEY` and `GITHUB_TOKEN`.

Do not commit `.env` or share your tokens. Use a fine-grained GitHub token and
grant only the repository access and permissions required for your tasks.

## Run

```bash
python main.py
```

Example prompts:

```text
Show my GitHub repositories
List branches in owner/repository
Read the README.md file in owner/repository
Show the content of main.py in owner/repository
Create a branch called feature/login in owner/repository
Create a pull request from feature/login to main in owner/repository
```

Use the exact `owner/repository` value when referring to a repository.

## Web UI (Streamlit)

```bash
streamlit run streamlit_app.py --server.address localhost
```

Opens at `http://localhost:8501`. Write tools pause the agent until you choose
Approve or Reject and press Submit. Keep `--server.address localhost`: anyone who
can open the page can use your GitHub token.

## Write-operation confirmation

The app asks for terminal confirmation before executing any tool that the GitHub
MCP server does not mark as read-only (e.g. repository and branch creation, file
updates, pull requests, reviews, issues, comments, and merges). Tools with no
read-only marking also ask. Answer `y` to proceed; any other answer cancels that
tool call.

This is a safety guard, not a substitute for reviewing the operation. Check the
tool name and arguments before approving. GitHub permissions remain the final
authority for what the token can change.

## Conversation memory

The agent remembers earlier messages and tool results, so follow-up requests work.
Memory lasts until you exit. Long sessions send more text to OpenAI on each turn,
so restart the app to start fresh.

## Configuration

- `OPENAI_API_KEY`: required
- `GITHUB_TOKEN`: required
- `OPENAI_MODEL`: optional; defaults to `gpt-4o-mini`

The server URL is configured in `main.py` as:

`https://api.githubcopilot.com/mcp/`

Authentication is sent as an HTTP `Authorization: Bearer ...` header.

## Troubleshooting

- **401 / 403:** Check that the PAT is valid, has not expired, and has the
  required repository permissions.
- **No tools discovered:** Check network access and GitHub MCP availability.
- **OpenAI authentication error:** Check `OPENAI_API_KEY`.
- **Package/API mismatch:** Upgrade the dependencies in the active virtual
  environment with `pip install -U -r requirements.txt`.

## Notes

This is a starter project. Tool names and capabilities can change with the
GitHub MCP server. The confirmation wrapper relies on the server's `readOnlyHint`
marking for each tool.
