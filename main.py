import asyncio
import os
from getpass import getpass

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI

load_dotenv()

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"
SYSTEM_PROMPT = """You are a helpful GitHub assistant operating through the official
GitHub Remote MCP server. Help the user inspect repositories, branches and files,
and perform requested GitHub tasks using the available tools.

Rules:
- Use tools for GitHub facts; do not invent repository names, branches, file contents,
  commit SHAs, or pull-request URLs.
- Ask for missing repository/branch/path details when necessary.
- Before any write action, explain what will change. The application will separately
  ask the user for confirmation before executing write tools.
- Prefer the least-destructive operation. Never claim a write succeeded unless the
  tool confirms it.
"""

def needs_confirmation(tool) -> bool:
    """Confirm every tool that the server does not explicitly mark as read-only."""
    return (tool.metadata or {}).get("readOnlyHint") is not True

def make_confirming_tool(tool):
    """Wrap an MCP tool so terminal confirmation is required for write operations."""
    async def run_tool(**kwargs):
        if needs_confirmation(tool):
            print("\n[GitHub write operation]")
            print(f"Tool: {tool.name}")
            print(f"Arguments: {kwargs}")
            answer = input("Allow this GitHub change? [y/N]: ").strip().lower()
            if answer not in ("y", "yes"):
                return "Cancelled by user. No GitHub change was made."
        try:
            return await tool.ainvoke(kwargs)
        except Exception as exc:
            # Report the failure to the model so the turn (and its history) completes.
            return f"Tool {tool.name} failed: {type(exc).__name__}: {exc}"

    return StructuredTool.from_function(
        coroutine=run_tool,
        name=tool.name,
        description=tool.description or f"GitHub MCP tool: {tool.name}",
        args_schema=tool.args_schema,
    )

async def main():
    openai_key = os.getenv("OPENAI_API_KEY")
    github_token = os.getenv("GITHUB_TOKEN")

    if not openai_key:
        raise SystemExit("OPENAI_API_KEY is missing. Add it to your .env file.")
    if not github_token:
        raise SystemExit("GITHUB_TOKEN is missing. Add it to your .env file.")

    model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    client = MultiServerMCPClient({
        "github": {
            "transport": "http",
            "url": GITHUB_MCP_URL,
            "headers": {
                "Authorization": f"Bearer {github_token}",
            },
        }
    })

    print("Connecting to GitHub Remote MCP server...")
    mcp_tools = await client.get_tools()
    if not mcp_tools:
        raise SystemExit(
            "No GitHub tools were discovered. Check your token, network, "
            "and GitHub MCP server access."
        )

    tools = [make_confirming_tool(tool) for tool in mcp_tools]
    model = ChatOpenAI(model=model_name, temperature=0)
    agent = create_agent(model=model, tools=tools, system_prompt=SYSTEM_PROMPT)

    print(f"Connected. Discovered {len(tools)} GitHub tools.")
    print("Ask about repositories, branches, files, or GitHub changes.")
    print("Type 'exit' or 'quit' to stop.\n")

    # Conversation memory for this session; it is cleared when the program exits.
    history = []

    while True:
        try:
            user_input = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break
        if not user_input:
            continue

        user_message = {"role": "user", "content": user_input}
        try:
            result = await agent.ainvoke({"messages": history + [user_message]})
            messages = result.get("messages", [])
            if messages:
                history = messages
                final_message = messages[-1]
                content = getattr(final_message, "content", final_message)
                if isinstance(content, list):
                    content = "\n".join(
                        part.get("text", str(part)) if isinstance(part, dict) else str(part)
                        for part in content
                    )
                print(f"\nAgent> {content}\n")
            else:
                print(f"\nAgent> {result}\n")
        except Exception as exc:
            history += [user_message, {
                "role": "assistant",
                "content": "That request ended with an error. Some actions may "
                           "already have run, so check GitHub before retrying.",
            }]
            print(f"\nError: {type(exc).__name__}: {exc}\n")

if __name__ == "__main__":
    asyncio.run(main())
