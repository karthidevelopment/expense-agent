"""Talk to an AI model: Claude (API) or Ollama (local), chosen in backend/.env.

Both "sessions" offer the same three things, so the agent loop doesn't care which is used:
    session = make_session(system, user_message, tools)
    text, calls = session.next()          # ask the model
    session.add_results([(call, result)])  # give it the tool results
"""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

PROVIDER = os.getenv("LLM_PROVIDER", "ollama").lower()
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:4b")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")


class LLMUnavailable(Exception):
    """The model can't be reached (Ollama not running, no internet, bad API key...)."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


# ---------- Ollama (local) ----------

class OllamaSession:
    def __init__(self, system: str, user_message: str, tools: list, chat_fn=None):
        if chat_fn is None:
            from ollama import chat as chat_fn
        self.chat_fn = chat_fn
        self.tools = tools
        self.provider = "ollama"
        self.input_tokens = 0       # local model: free, so we don't count its tokens
        self.output_tokens = 0
        self.messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user_message},
        ]

    def next(self) -> tuple[str, list[ToolCall]]:
        try:
            response = self.chat_fn(
                model=OLLAMA_MODEL,
                messages=self.messages,
                tools=self.tools,
                think=False,
                keep_alive="30m",
                options={"num_ctx": 4096},
            )
        except (ConnectionError, OSError) as err:
            raise LLMUnavailable("The local AI model is not running. Start Ollama.") from err
        msg = response.message
        calls = [
            ToolCall(id=str(i), name=c.function.name, args=dict(c.function.arguments))
            for i, c in enumerate(msg.tool_calls or [])
        ]
        if calls:
            self.messages.append(msg)
        return msg.content or "", calls

    def add_results(self, results: list[tuple[ToolCall, str]]) -> None:
        for call, result in results:
            self.messages.append({"role": "tool", "tool_name": call.name, "content": result})


# ---------- Claude (API) ----------

def to_claude_tools(tools: list) -> list:
    """Our tool list uses the Ollama/OpenAI shape; Claude wants name/description/input_schema."""
    return [
        {
            "name": t["function"]["name"],
            "description": t["function"]["description"],
            "input_schema": t["function"]["parameters"],
        }
        for t in tools
    ]


class ClaudeSession:
    def __init__(self, system: str, user_message: str, tools: list, client=None):
        if client is None:
            import anthropic
            if not os.getenv("ANTHROPIC_API_KEY"):
                raise LLMUnavailable("ANTHROPIC_API_KEY is missing in backend/.env")
            client = anthropic.Anthropic()          # reads ANTHROPIC_API_KEY from the environment
        self.client = client
        self.system = system
        self.provider = "claude"
        self.input_tokens = 0       # added up over all calls in this conversation (for the credit tracker)
        self.output_tokens = 0
        self.tools = to_claude_tools(tools)
        self.messages = [{"role": "user", "content": user_message}]

    def next(self) -> tuple[str, list[ToolCall]]:
        import anthropic
        try:
            response = self.client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=1024,
                system=self.system,
                tools=self.tools,
                messages=self.messages,
            )
        except anthropic.AuthenticationError as err:
            raise LLMUnavailable("The Claude API key is not valid. Check backend/.env") from err
        except anthropic.APIConnectionError as err:
            raise LLMUnavailable("Cannot reach Claude. Check your internet connection.") from err
        except anthropic.APIStatusError as err:
            raise LLMUnavailable(f"Claude API error: {err.message}") from err

        usage = getattr(response, "usage", None)    # every Claude reply reports its token counts
        if usage is not None:
            self.input_tokens += usage.input_tokens
            self.output_tokens += usage.output_tokens

        text = "".join(b.text for b in response.content if b.type == "text")
        calls = [
            ToolCall(id=b.id, name=b.name, args=dict(b.input))
            for b in response.content
            if b.type == "tool_use"
        ]
        if calls:
            self.messages.append({"role": "assistant", "content": response.content})
        return text, calls

    def add_results(self, results: list[tuple[ToolCall, str]]) -> None:
        # Claude needs ALL tool results of one turn together, in one user message
        self.messages.append({
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": call.id, "content": result}
                for call, result in results
            ],
        })


def make_session(system: str, user_message: str, tools: list, chat_fn=None):
    """Pick the provider. Passing chat_fn (used by tests) always means a fake Ollama."""
    if chat_fn is not None:
        return OllamaSession(system, user_message, tools, chat_fn=chat_fn)
    if PROVIDER == "claude":
        return ClaudeSession(system, user_message, tools)
    return OllamaSession(system, user_message, tools)
