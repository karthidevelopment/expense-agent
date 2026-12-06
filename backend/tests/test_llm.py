from types import SimpleNamespace as NS

from app import agent
from app import expenses as ex
from app.db import get_connection, init_db
from app.llm import ClaudeSession, to_claude_tools


class FakeClaude:
    """Pretends to be the Anthropic client: returns prepared responses in order."""

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.sent = []                      # what we sent each time, to check the format
        self.messages = self                # so client.messages.create(...) works

    def create(self, **kwargs):
        self.sent.append({**kwargs, "messages": list(kwargs["messages"])})  # copy: the list keeps growing
        return next(self.responses)


def tool_use(id, name, input):
    return NS(content=[NS(type="tool_use", id=id, name=name, input=input)])


def text(t):
    return NS(content=[NS(type="text", text=t)])


def test_tools_converted_to_claude_format():
    tools = to_claude_tools(agent.TOOLS)
    assert tools[0]["name"] == "total_by_category"
    assert "input_schema" in tools[0]


def test_claude_session_find_then_edit(tmp_path, monkeypatch):
    conn = get_connection(tmp_path / "t.db")
    init_db(conn)
    ex.add_expense(conn, 820, "Food", "Zomato", "2026-12-18")

    fake = FakeClaude(
        tool_use("t1", "find_expenses", {"text": "zomato"}),
        tool_use("t2", "edit_expense", {"expense_id": 1, "amount": 280}),
    )
    monkeypatch.setattr(
        agent, "make_session",
        lambda system, user, tools, chat_fn=None: ClaudeSession(system, user, tools, client=fake),
    )

    out = agent.run_agent(conn, "the zomato on 18 dec was 280")
    assert out["pending"]["tool"] == "edit_expense"

    # the second request must carry the tool result back, linked by the tool_use id
    second = fake.sent[1]["messages"]
    assert second[-1]["content"][0]["type"] == "tool_result"
    assert second[-1]["content"][0]["tool_use_id"] == "t1"
    assert "Zomato" in second[-1]["content"][0]["content"]


def test_claude_session_plain_answer(tmp_path, monkeypatch):
    conn = get_connection(tmp_path / "t.db")
    init_db(conn)
    fake = FakeClaude(text("Hello!"))
    monkeypatch.setattr(
        agent, "make_session",
        lambda system, user, tools, chat_fn=None: ClaudeSession(system, user, tools, client=fake),
    )
    assert agent.run_agent(conn, "hi") == {"reply": "Hello!", "pending": None}