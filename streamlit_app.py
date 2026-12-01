"""Streamlit web UI for the GitHub agent.

Run with: streamlit run streamlit_app.py --server.address localhost
"""
import asyncio
import os
import threading
import uuid

import streamlit as st
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware, wrap_tool_call
from langchain_core.messages import ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

# Importing main also loads the .env file.
from main import GITHUB_MCP_URL, SYSTEM_PROMPT, needs_confirmation


@st.cache_resource
def get_event_loop():
    """One background event loop, so async clients survive Streamlit reruns."""
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    return loop


def run_async(coroutine):
    return asyncio.run_coroutine_threadsafe(coroutine, get_event_loop()).result()


@wrap_tool_call
async def report_tool_errors(request, handler):
    """Report tool failures to the model so the conversation stays usable."""
    try:
        return await handler(request)
    except Exception as exc:
        return ToolMessage(
            content=f"Tool failed: {type(exc).__name__}: {exc}",
            tool_call_id=request.tool_call["id"],
            status="error",
        )


@st.cache_resource(show_spinner="Connecting to GitHub...")
def build_agent():
    openai_key = os.getenv("OPENAI_API_KEY")
    github_token = os.getenv("GITHUB_TOKEN")
    if not openai_key or not github_token:
        raise RuntimeError("Add OPENAI_API_KEY and GITHUB_TOKEN to your .env file.")

    client = MultiServerMCPClient({
        "github": {
            "transport": "http",
            "url": GITHUB_MCP_URL,
            "headers": {"Authorization": f"Bearer {github_token}"},
        }
    })
    tools = run_async(client.get_tools())
    if not tools:
        raise RuntimeError("No GitHub tools were discovered.")

    # Pause before every tool that is not marked read-only.
    approval = HumanInTheLoopMiddleware(interrupt_on={
        tool.name: {"allowed_decisions": ["approve", "reject"]}
        for tool in tools
        if needs_confirmation(tool)
    })
    return create_agent(
        model=ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0),
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        middleware=[approval, report_tool_errors],
        checkpointer=InMemorySaver(),
    )


def run_agent(agent, payload, config):
    try:
        with st.spinner("Working..."):
            run_async(agent.ainvoke(payload, config))
    except Exception as exc:
        st.session_state.error = (
            f"{type(exc).__name__}: {exc}\n\nSome actions may already have run, "
            "so check GitHub before retrying. If errors continue, start a new chat."
        )
    st.rerun()


st.set_page_config(page_title="GitHub Agent", page_icon="🐙")
st.title("GitHub Agent")

if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())

if st.sidebar.button("New chat"):
    st.session_state.thread_id = str(uuid.uuid4())
    st.session_state.pop("error", None)

try:
    agent = build_agent()
except Exception as exc:
    st.error(f"Could not start the agent: {type(exc).__name__}: {exc}")
    st.stop()

config = {"configurable": {"thread_id": st.session_state.thread_id}}
state = agent.get_state(config)

for message in state.values.get("messages", []):
    if message.type in ("human", "ai") and message.text:
        with st.chat_message("user" if message.type == "human" else "assistant"):
            st.markdown(message.text)

if "error" in st.session_state:
    st.error(st.session_state.pop("error"))

pending = [action for item in state.interrupts for action in item.value["action_requests"]]

if pending:
    st.warning("The agent wants to change something on GitHub. Review before approving.")
    # The key is unique per pause, so an earlier choice never carries over.
    pause_id = state.interrupts[0].id
    with st.form(f"approval-{pause_id}"):
        choices = []
        for index, action in enumerate(pending):
            st.markdown(f"**Tool:** `{action['name']}`")
            st.json(action["args"])
            choices.append(st.radio(
                "Decision",
                ["Reject", "Approve"],
                key=f"decision-{pause_id}-{index}",
                horizontal=True,
            ))
        submitted = st.form_submit_button("Submit")
    if submitted:
        decisions = [
            {"type": "approve"} if choice == "Approve"
            else {"type": "reject", "message": "Cancelled by user. No GitHub change was made."}
            for choice in choices
        ]
        run_agent(agent, Command(resume={"decisions": decisions}), config)

prompt = st.chat_input("Ask about your repositories", disabled=bool(pending))
if prompt:
    with st.chat_message("user"):
        st.markdown(prompt)
    run_agent(agent, {"messages": [{"role": "user", "content": prompt}]}, config)
