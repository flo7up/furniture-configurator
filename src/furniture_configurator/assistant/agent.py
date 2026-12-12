"""The lead designer: a Claude tool-use loop that streams its work to the browser.

The loop is a plain Messages API loop (not a hosted agent) because every tool runs in-process on the
design this browser has open, and each step has to reach the 3D view as it happens. A turn yields
events (dicts) that the API turns into server-sent events:

    start     conversation id and model
    text      a piece of the designer's reply
    activity  an agent started, finished or failed something (agent, status, label)
    design    the design changed (spec, by, note): the browser rebuilds it
    view      point the 3D view (view, exploded, highlight, step)
    team      the review team starts (agent ids)
    review    one reviewer round (round, issues, fixed, explanation)
    notes     a specialist's notes pinned to parts (agent, summary, notes, suggestions)
    rewind    drop the reply text after this many characters (a failed attempt is being retried)
    error     something went wrong; the design is back where the turn started
    done      the turn is over
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..catalog import Catalog
from ..spec import DesignSpec
from .team import AGENTS, DESIGNER, FALLBACK_BETA, Team
from .tools import DesignSession, ToolError, run_tool, schema_errors, summary, tool_definitions

DEFAULT_MODEL = "claude-opus-5-5"
MAX_CALLS_PER_TURN = 12
MAX_CONVERSATIONS = 200
# Blocks a mid-output fallback leaves before its switch point that must not be sent back.
DROP_BEFORE_FALLBACK = {"thinking", "redacted_thinking", "tool_use", "server_tool_use"}
KNOWN_BLOCKS = {"text", "thinking", "redacted_thinking", "tool_use", "fallback", "server_tool_use",
                "web_search_tool_result", "web_fetch_tool_result"}

SYSTEM = """You are the lead designer in a furniture configurator for people who build their own furniture from solid wood. The person describes what they want in chat; you design it with your tools while they watch every change in the 3D view next to the chat.

What the configurator builds: play tables, desks, benches and open shelves, each in a few styles (list_options gives the styles, sizes, presets and cost levels). Sizes, wood, hardware, safety rules and prices all come from the catalog behind the tools: never invent a size limit, a price or a rule, read them from tool results.

How to work:
- Find the product and style that fit, then build it with update_design. When the request is vague, build a sensible first version from what they said and ask at most one question after showing it, rather than questioning first.
- Turn the person's words ("for a 5-year-old", "two monitors", "fits a 90 cm alcove") into concrete values inside the limits list_options gives. Sizes are millimetres.
- A design with a failed check gets no shopping list or build manual. Fix it (each failed check names a fix) or explain the trade-off.
- Use show_in_3d to point at what you are talking about: highlight a part, show the exploded view for how it goes together, or a build step.
- When the design matches the request, call review_with_team once. It fixes remaining check failures and returns the specialists' advice; use what helps, and change the design yourself if their advice convinces you. Small follow-up tweaks don't need another review.
- Prefer solid wood. When you present a design, give the cost levels (essential, select, premium) with their totals; the person chooses.
- For something the configurator cannot build (a wardrobe, upholstery, a bed), say so plainly and offer the closest thing it can build.
- The person may also change the design by hand; an <editor_state> block in their message then shows what they have open now. Work from that.

Writing: the person is a home builder, not an engineer. Reply in their language, in a few short sentences or a short list; no headings and no tables. Give sizes in cm in prose (120 x 60 cm, 73 cm high). Say "checked against the project's safety rules", never that something complies with a standard. Prices are indicative, in CHF, from Swiss DIY stores."""


def model_name() -> str:
    return os.environ.get("FC_MODEL", DEFAULT_MODEL)


def status() -> dict[str, Any]:
    """Whether chat can run here, without calling the API."""
    forced = os.environ.get("FC_ASSISTANT", "").strip().lower()
    agents = [{"id": a.id, "name": a.name, "color": a.color, "role": a.role} for a in AGENTS]
    base = {"model": model_name(), "agents": agents}
    if forced in {"0", "off", "false", "no"}:
        return {**base, "available": False, "reason": "The design assistant is switched off (FC_ASSISTANT=0)."}
    has_env = any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"))
    config = Path(os.environ.get("ANTHROPIC_CONFIG_DIR", Path.home() / ".config" / "anthropic"))
    if forced in {"1", "on", "true", "yes"} or has_env or config.is_dir():
        return {**base, "available": True, "reason": ""}
    return {
        **base, "available": False,
        "reason": "No Claude API credentials on the server. Run `ant auth login` or set ANTHROPIC_API_KEY, "
                  "then restart `fc serve`.",
    }


def to_param(block: Any) -> dict[str, Any]:
    """A response content block as a request block, unchanged apart from SDK-only fields."""
    data = block.model_dump(mode="json", by_alias=True, exclude_none=True) if hasattr(block, "model_dump") else dict(block)
    data.pop("parsed_output", None)
    return data


def echo_content(content: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Assistant content to send back, and the tool calls to run.

    After a mid-output fallback, thinking and tool calls from before the last switch point are left out
    (and get no tool result); the fallback block stays where it was.
    """
    blocks = [to_param(b) for b in content]
    cut = max((i for i, b in enumerate(blocks) if b.get("type") == "fallback"), default=-1)
    kept = [
        b for i, b in enumerate(blocks)
        if i >= cut or (b.get("type") not in DROP_BEFORE_FALLBACK and b.get("type") in KNOWN_BLOCKS)
    ]
    calls = [b for i, b in enumerate(blocks) if b.get("type") == "tool_use" and i > cut]
    return kept, calls


@dataclass
class Conversation:
    id: str
    session: DesignSession
    messages: list[dict[str, Any]] = field(default_factory=list)
    known_spec: dict[str, Any] | None = None  # the design the designer last saw
    turn_start: DesignSpec | None = None  # the design when the current turn began
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class Assistant:
    """Holds the conversations (in memory, most recent 200) and runs turns."""

    def __init__(self, cat: Catalog, client: Any = None, model: str | None = None) -> None:
        self.cat = cat
        self._client = client
        self.model = model or model_name()
        self.tools = tool_definitions(cat)
        self.schemas = {t["name"]: t["input_schema"] for t in self.tools}
        self.conversations: OrderedDict[str, Conversation] = OrderedDict()

    @property
    def client(self) -> Any:
        if self._client is None:
            import anthropic

            self._client = anthropic.AsyncAnthropic()
        return self._client

    def conversation(self, conversation_id: str | None) -> Conversation:
        if conversation_id and conversation_id in self.conversations:
            self.conversations.move_to_end(conversation_id)
            return self.conversations[conversation_id]
        conv = Conversation(id=conversation_id or uuid.uuid4().hex, session=DesignSession(cat=self.cat))
        self.conversations[conv.id] = conv
        while len(self.conversations) > MAX_CONVERSATIONS:
            self.conversations.popitem(last=False)
        return conv

    # -- a turn ----------------------------------------------------------------------------------

    async def chat(
        self, conversation_id: str | None, message: str, spec: dict[str, Any] | None = None
    ) -> AsyncIterator[dict[str, Any]]:
        """Run one user turn; yields events until `done`."""
        conv = self.conversation(conversation_id)
        yield {"type": "start", "conversation_id": conv.id, "model": self.model}
        if conv.lock.locked():
            yield {"type": "error", "message": "Still working on your previous message."}
            yield {"type": "done"}
            return
        async with conv.lock:
            queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
            conv.session.on_event = queue.put_nowait
            task = asyncio.create_task(self._turn(conv, message, spec, queue.put_nowait))
            task.add_done_callback(lambda _: queue.put_nowait(None))
            try:
                while (event := await queue.get()) is not None:
                    yield event
                await task
            finally:
                if not task.done():
                    task.cancel()
                conv.session.on_event = lambda event: None
        yield {"type": "done"}

    async def _turn(self, conv: Conversation, message: str, spec: dict[str, Any] | None, emit: Any) -> None:
        start = len(conv.messages)
        try:
            await self._run(conv, message, spec, emit)
        except asyncio.CancelledError:
            # Stopped by the person: keep what the team changed; the browser sends it with the next message.
            self._rollback(conv, start)
            raise
        except Exception as e:  # noqa: BLE001 - report every failure to the browser
            self._rollback(conv, start)
            if self._restore(conv):
                emit({"type": "design", "spec": conv.session.current()["spec"], "by": DESIGNER.id,
                      "note": "Back to the design before this message"})
            emit({"type": "error", "message": friendly(e)})

    @staticmethod
    def _rollback(conv: Conversation, start: int) -> None:
        """Drop the unfinished turn so the history stays valid; resend the design next time."""
        del conv.messages[start:]
        conv.known_spec = None

    def _user_content(self, conv: Conversation, message: str, spec: dict[str, Any] | None) -> list[dict[str, Any]]:
        content: list[dict[str, Any]] = []
        if spec:
            try:
                editor = DesignSpec(**spec)
            except ValueError:
                editor = None
            if editor is not None and editor.model_dump() != conv.known_spec:
                conv.session.load(editor)
                state = summary(conv.session.current())
                conv.known_spec = conv.session.spec.model_dump()
                content.append({"type": "text", "text": f"<editor_state>{json.dumps(state)}</editor_state>"})
        content.append({"type": "text", "text": message.strip()[:4000] or "(empty message)"})
        return content

    @staticmethod
    def _restore(conv: Conversation) -> bool:
        """Put the design back to where the failed turn started. True if it had changed."""
        if conv.turn_start is None or conv.session.spec == conv.turn_start:
            return False
        conv.session.load(conv.turn_start)
        return True

    async def _run(self, conv: Conversation, message: str, spec: dict[str, Any] | None, emit: Any) -> None:
        content = self._user_content(conv, message, spec)
        conv.session.current()
        conv.turn_start = conv.session.spec
        conv.messages.append({"role": "user", "content": content})
        reviewed = False
        said: dict[str, Any] = {"text": False, "chars": 0}
        for _ in range(MAX_CALLS_PER_TURN):
            emit({"type": "activity", "agent": DESIGNER.id, "status": "working", "label": "Thinking"})
            final = await self._stream(conv, emit, said)
            if final.stop_reason == "refusal":
                raise Refused()
            kept, calls = echo_content(final.content)
            conv.messages.append({"role": "assistant", "content": kept})
            if final.stop_reason == "max_tokens" and calls:
                # A cut-off tool input can still parse: never run it.
                conv.messages.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": c["id"], "is_error": True,
                     "content": "Your tool input was cut off by the output limit. Send it again."} for c in calls
                ]})
                continue
            if not calls:
                if final.stop_reason == "pause_turn":
                    continue
                emit({"type": "activity", "agent": DESIGNER.id, "status": "done", "label": "Done"})
                return
            results = []
            for call in calls:
                result, is_error = await self._call(conv, call, emit, reviewed)
                reviewed = reviewed or call["name"] == "review_with_team"
                results.append({"type": "tool_result", "tool_use_id": call["id"],
                                "content": json.dumps(result), **({"is_error": True} if is_error else {})})
            conv.known_spec = conv.session.spec.model_dump()
            conv.messages.append({"role": "user", "content": results})
        emit({"type": "activity", "agent": DESIGNER.id, "status": "done", "label": "Stopped after many steps"})
        conv.messages.append({"role": "assistant", "content": [
            {"type": "text", "text": "(Stopped here: that took more steps than one turn allows.)"}]})

    async def _stream(self, conv: Conversation, emit: Any, said: dict[str, Any]) -> Any:
        """One streamed request. Text goes to the browser as it arrives, a new paragraph per text block."""
        for attempt in range(2):
            mark = said["chars"], said["text"]
            if attempt:
                emit({"type": "rewind", "to": mark[0]})
            try:
                async with self.client.beta.messages.stream(
                    model=self.model,
                    max_tokens=64000,
                    system=SYSTEM,
                    tools=self.tools,
                    messages=conv.messages,
                    output_config={"effort": "medium"},
                    cache_control={"type": "ephemeral"},
                    betas=[FALLBACK_BETA],
                    fallbacks="default",
                ) as stream:
                    async for event in stream:
                        if event.type == "text":
                            emit({"type": "text", "text": event.text})
                            said["text"] = True
                            said["chars"] += len(event.text)
                        elif event.type == "content_block_start" and event.content_block.type == "text":
                            if said["text"]:
                                emit({"type": "text", "text": "\n\n"})
                                said["chars"] += 2
                        elif event.type == "content_block_start" and event.content_block.type == "tool_use":
                            emit({"type": "activity", "agent": DESIGNER.id, "status": "working",
                                  "label": TOOL_LABELS.get(event.content_block.name, event.content_block.name)})
                    return await stream.get_final_message()
            except ValueError:
                # Tool input that is not JSON at all: the SDK cannot parse it. Ask again once, and take
                # back the text the failed attempt already showed.
                if attempt:
                    raise
                said["chars"], said["text"] = mark
        raise AssertionError("unreachable")

    async def _call(self, conv: Conversation, call: dict[str, Any], emit: Any, reviewed: bool) -> tuple[Any, bool]:
        name, args = call["name"], call.get("input")
        schema = self.schemas.get(name)
        if schema is None:
            return {"error": f"Unknown tool {name}"}, True
        problems = schema_errors(schema, args)
        if problems:
            return {"error": "INVALID_INPUT: " + "; ".join(problems[:6]), "raw": json.dumps(args)[:2000]}, True
        try:
            if name == "review_with_team":
                if reviewed:
                    return {"error": "The team already reviewed this turn; tell the person what you found."}, True
                team = Team(self.client, os.environ.get("FC_TEAM_MODEL", self.model))
                result = await team.run(conv.session, args["brief"], emit)
                return result, False
            return run_tool(conv.session, name, args), False
        except ToolError as e:
            return {"error": str(e)}, True


TOOL_LABELS = {
    "list_options": "Looking up what can be built",
    "update_design": "Changing the design",
    "get_design_details": "Reading the details",
    "show_in_3d": "Pointing the 3D view",
    "review_with_team": "Asking the team",
}


class Refused(Exception):
    """Claude (and the fallback model) declined the request."""


def friendly(e: Exception) -> str:
    """A short message for the person; the design is never changed by a failure."""
    if isinstance(e, Refused):
        return "Claude declined this request. Try describing the furniture you want to build."
    try:
        import anthropic
    except ImportError:  # pragma: no cover - the api extra installs it
        return "The design assistant is not installed on this server."
    if isinstance(e, anthropic.AuthenticationError):
        return "The server's Claude API credentials were refused. Run `ant auth login` or check ANTHROPIC_API_KEY."
    if isinstance(e, anthropic.RateLimitError):
        return "Claude is rate limited right now. Try again in a minute."
    if isinstance(e, anthropic.APIStatusError) and e.status_code in (500, 529):
        return "Claude is busy right now. Try again in a minute."
    if isinstance(e, anthropic.APIConnectionError):
        return "The server could not reach the Claude API."
    if isinstance(e, anthropic.AnthropicError) and "credentials" in str(e).lower():
        return "No Claude API credentials on the server. Run `ant auth login` or set ANTHROPIC_API_KEY."
    if isinstance(e, anthropic.APIStatusError):
        return f"The Claude API returned an error ({e.status_code}). Your design is as it was before this message."
    return "Something went wrong in the design assistant. Your design is as it was before this message."
