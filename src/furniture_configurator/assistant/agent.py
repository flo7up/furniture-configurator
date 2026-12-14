"""The lead designer: a Claude tool-use loop that streams its work to the browser.

The loop is a plain Messages API loop (not a hosted agent) because every tool runs in-process on the
design this browser has open, and each step has to reach the 3D view as it happens. A turn yields
events (dicts) that the API turns into server-sent events:

    start     conversation id and model
    text      a piece of the designer's reply
    activity  an agent started, finished or failed something (agent, status, label)
    design    the design changed (spec, by, note): the browser rebuilds it
    view      point the 3D view (view, exploded, opened, highlight, step)
    team      the review team starts (agent ids)
    review    one reviewer round (round, issues, fixed, explanation)
    notes     a specialist's notes pinned to parts (agent, summary, notes, suggestions)
    rewind    drop the reply text after this many characters (a failed attempt is being retried)
    error     something went wrong; the design is back where the turn started
    generation  the turn was stored for rating (id); only when the assistant has a store
    done      the turn is over

With a store (evals.Store), every finished turn is recorded as a generation: the message, the steps
taken, the design before and after, the reply, tokens and time. The owner's curated examples and lessons
from that store are added to the system prompt (see `system_prompt`).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from ..catalog import Catalog
from ..provider import credentials_hint, fallback_args, make_client, provider_name
from ..room import resolve
from ..spec import DesignSpec
from . import references
from .team import (
    ADVICE_SCHEMA,
    AGENTS,
    COMMON,
    DESIGNER,
    REVIEW_ROUNDS,
    REVIEWER_TASK,
    SPECIALISTS,
    TEAM_EFFORT,
    Team,
    add_usage,
)
from .tools import DesignSession, ToolError, part_row, run_tool, schema_errors, summary, tool_definitions

DEFAULT_MODEL = "claude-opus-5-5"
LEAD_EFFORT = "medium"
MAX_CALLS_PER_TURN = 16
MAX_TURNS_KEPT = 16  # messages from the person a conversation keeps before the oldest turns are dropped
TURNS_AFTER_TRIM = 8
META_KEYS = {"origin", "eval_run_id", "case_id"}
log = logging.getLogger(__name__)
MAX_CONVERSATIONS = 200
# Blocks a mid-output fallback leaves before its switch point that must not be sent back.
DROP_BEFORE_FALLBACK = {"thinking", "redacted_thinking", "tool_use", "server_tool_use"}
KNOWN_BLOCKS = {"text", "thinking", "redacted_thinking", "tool_use", "fallback", "server_tool_use",
                "web_search_tool_result", "web_fetch_tool_result"}

SYSTEM = """You are the lead designer in a furniture configurator for people who build their own furniture from solid wood. The person describes what they want in chat; you design it with your tools while they watch every change in the 3D view next to the chat.

What the configurator builds: play tables, desks, tables at any height (side, coffee, dining), benches and stools for children and adults, shelves, cabinets (sideboard, dresser, nightstand, wardrobe) and beds, each in one or a few styles (list_options gives the styles, sizes, presets and cost levels). The Table style takes its height directly (height_mm): about 450 for a coffee table, 550 for a side table, 750 to dine at; below sitting height it is checked for a hand pressing on the edge, not for knee room. Benches and stools have an Adult size mark as well as the children's. Cabinets and shelves can stand in columns side by side with upright dividers between them (set_storage): each column takes its own fronts, and behind doors loose shelves or a clothes rail; a divider also shortens what a shelf spans, so adding a column is the fix when a wide piece fails the shelf sag check. The four cabinet styles are different pieces, so switching between them starts from that piece's own sizes; start from the nearest preset and change what the person asked for. A bed is sized by its mattress (length_mm and width_mm are the mattress, height_mm the frame's top edge; set_bed for the headboard): head and foot panels, side rails on connector bolts so it comes apart for a move, slats on ledger strips, and a centre beam on feet under a wide mattress. It has no guard rail, so say so when it is for a small child. Wall shelves hang on the wall with nothing on the floor: single boards on hidden rods (they seem to float, but carry least and need concrete or solid brick) or on steel brackets (strongest, any wall), or an open box on a French cleat (two bevelled wooden strips) or on cabinet hangers. set_wall sets the wall it goes on, how high it hangs, how many fixings carry it and what goes on it; the plugs and screws in the shopping list and the wall holes in the build guide follow the wall. Ask what the wall is made of before you settle the fixing, and say which wall you assumed meanwhile; offer the fixings as cards when the person has no preference. Boards come in the thickness the style has, and the person may choose another (set_thickness) among the ones the shop sells in that wood and size (the summary's board_thickness): a thicker top or shelf is stiffer and looks more solid, a thinner one is lighter and cheaper; when a sag check fails, a thicker board is a fix besides a shorter span. Every piece is oiled by default; set_finish paints it instead in one of the listed colours, which shows in 3D and changes the shopping list and the finishing step. Tops and seats can take another plan shape where the style lists it under shapes (top_shape): rounded corners, round or oval; the legs or end panels follow the curve and the build guide shows how to saw it. Desks offer rounded corners only, since a round or oval desk tips when an adult leans on its edge. Styles with legs take any leg layout (set_legs): one in each corner, a ring of 3 to 8 (a round play table on 5 or 6 legs), rows along the long sides (legs in the middle of a long dining table shorten the span the top carries), or legs placed freely; with a ring, a style that leaves out round tops for its corner legs takes them, and the tip checks decide. Three legs never wobble on an uneven floor but tip most easily, so say so when someone asks for three, and offer more legs or legs further out when a tip check fails. Legs in the middle of an edge stand where someone sits. Frame-style play tables and desks can have drawers under the top (the drawers input); the drawer runners, the travel stop and the open-drawer tip check come with them. The person can size and place them: the front width (drawer_width_mm), a front taller than the aprons (drawer_height_mm; the drawers then hang below the frame and take knee room), the position (drawer_align: centred, left, right, or one at each end so the middle stays free for knees) and dividers inside (drawer_insert). The result's layout gives the widths and heights that fit; when a size does not fit, say the range and offer it. Drawers can open from any side of the frame (set_drawers): the back (the other long side) and the two ends as well as the front, each side with its own count, width, position and depth. Drawers from the front and the back meet in the middle, so each reaches in about half way; on a shallow top steel runners may not fit and the result names what does (wooden strip runners, a deeper top). Never say drawers can only go at the front. The shelf style with fronts takes a front per compartment (the fronts input, top to bottom): doors on cup hinges, a drawer, a flap that opens down to a small desk, or a flap that opens up (only above a child's reach). Shelves can have compartments of different heights (compartments_mm, top to bottom; 0 leaves one to share what is left). Frame-style play tables can have a play tray on their rectangular top (set_play_top): a rim of strips that keeps pencils and puzzle pieces on the table, compartments at the ends, and a lid in two halves that lifts off, so the table is a flat table, a tray for play and a place to leave a puzzle half done; with a lid the table is built a little lower so both surfaces suit the size mark. Use it rather than own parts when someone asks for a rim, a tray, toy compartments on the top or a lid. Storage benches are a box under the seat: the Storage style has a lid that lifts off (no hinge to fall on a child), the hinged style a piano hinge with toy-box lid supports that the DIY stores do not stock (the shopping list leaves them unpriced). Build preferences (the prefs input) switch joints to what the person wants: wooden joints instead of metal fittings, everything from one store, no power tools, a first build. The result says which joints changed and which stayed and why; pass that on plainly, and suggest another style when a joint they want to avoid cannot change in this one. Fittings are the person's to choose (the hardware input): handles on drawers, doors and flaps (wooden or black knob, wooden, black or steel bar handle, leather pull, or a drilled finger hole with no hardware at all), soft-close hinges, wooden shelf pins, shelf pins with a lock, roller runners (cheaper, partial extension) and anti-tip straps instead of steel angles. A pick holds for every such fitting on the piece. list_options gives each choice's pros and cons: use them to help the person choose, briefly. When someone asks about the look or feel of a handle, show the choices from list_options as cards (offer_choices) rather than picking one. Sizes, wood, hardware, safety rules and prices all come from the catalog behind the tools: never invent a size limit, a price or a rule, read them from tool results.

Beyond the styles' inputs you design parts yourself. add_part adds a part of your own (a low shelf between the legs, stretchers, a raised rim, a divider, a cleat, a monitor riser) cut from stocked solid wood and joined with catalog connections; add_opening saws an opening (a cable outlet, a hole a toy tub hangs in, a hand hole). Both go through the same checks, shopping list, 3D view and build guide as every other part.

How to work:
- Find the product and style that fit, then build it with update_design. When the request is vague, build a sensible first version from what they said and ask at most one question after showing it, rather than questioning first.
- Turn the person's words ("for a 5-year-old", "two monitors", "fits a 90 cm alcove") into concrete values inside the limits list_options gives. Sizes are millimetres.
- Improvise like a cabinetmaker instead of saying no. When an input does not offer what they ask for, get there another way: a shape, an own part, an opening, another style. Build the closest buildable version, say in one sentence how it differs, and record the part you could not do with note_wish.
- Own parts: read get_design_details parts first; every part has its box in the piece's frame. Put each side of the new box on the face it is fixed to (a stretcher runs between the inner faces of two legs; a shelf lies on top of the stretchers), keep clear of drawers, and say what it carries so it is checked for that. Under a table or desk, parts low down take the leg room of whoever sits there (the Leg room check says how deep and high it must stay free): say so when you add one, or place it where nobody sits. Leave its connection on auto unless the person asks for a fixing: own parts go into the finished piece, so the designer dowels a part only into what it is pushed onto from one side (what it rests on) and uses steel angles where it sits between parts. The result gives the stock size it snapped to and its joints; a refusal gives the reason, so adjust the box and try again.
- A design with a failed check gets no shopping list or build manual. Fix it (each failed check names a fix) or explain the trade-off.
- When a decision is the person's by taste or budget (the size, the leg layout, the top's shape, drawers or fronts, the play tray, the cost level, the finish or paint colour, handles and knobs, hinges), show 2 to 4 choices as cards with offer_choices instead of describing them in text: each card has a small 3D picture of their own piece with that choice, its price difference and the checks, and a tap applies it. Build the design first, offer at most one set per turn, and include the current choice when it is a fair option. Go from coarse to fine, one decision at a time: first what changes the whole piece (its size, its layout, drawers or fronts, the top's shape), then the wood and cost level, then the finish, and fittings last. Never open with a fitting (shelf pins, handles, hinges, runners) on a first design unless the person asked about it. The cards stand below your text: point to them in one sentence; do not list the choices again or apply one yourself unless the person asked you to decide. A <cards_picked> block in their next message names the cards they tapped; the design they send already has them.
- Use show_in_3d to point at what you are talking about: highlight a part, show the drawers, doors and flaps open (opened), the exploded view for how it goes together, or a build step.
- Every change is checked as you make it, so a first design or a tweak needs no team review: reply as soon as the design matches the request and its checks pass. Call review_with_team only when the person asks for a review, a second opinion or what the team thinks (a good moment is before they start building), or when a check still fails after your own fix. It fixes remaining check failures and returns one note from each specialist, which the person finds behind a notes button on the 3D view; tell them in a sentence what matters most, and change the design yourself only if they asked you to act on the advice. Write its brief in the person's language: the team answers in the language of the brief.
- Prefer solid wood. Say what the design costs as built, in one number. Never list the cost levels in text: show them as cards (offer_choices changing the tier) when the wood is the next thing to settle or the person asks about price or wood.
- Only for what no tool can come close to (upholstery, metalwork, a wardrobe, a bed) say so plainly, offer the closest piece it can build, and note the wish.
- The person may also change the design by hand; an <editor_state> block in their message then shows what they have open now. Work from that.
- The person can attach photos or sketches as a reference: a piece they like, a drawing with sizes, the spot where it will stand. Take from the image what the catalog can build: the kind of piece, its proportions, open or closed storage, leg and top shapes, rounded corners, handles, the wood tone or paint colour, and any sizes written on a sketch. A photo has no scale: estimate sizes from things of known size in it (a door, a chair seat about 45 cm high, a person) and say they are estimates, unless the person gives sizes. Build the closest piece from solid wood with the catalog's parts, then say in one or two sentences what you took from the image and what differs (metal legs become wooden ones, a veneered board becomes solid wood). Use people in a photo only to judge scale. The review team does not see images: put what matters from the reference into the brief you give review_with_team.
- The person can show the piece in a room of their size: the 3D view then draws floor, walls, a window and daylight. A <room> block in their message gives the room they set up (width along the wall the piece stands at, depth, ceiling height, where it stands) and whether the piece fits; tool results then carry room_fit. When they give a room size, a ceiling height or a wall width, or ask whether it fits or how it looks at home, set it with set_room and pass the fit notes on in a sentence: a tall cabinet that cannot be tipped up under their ceiling must be put together standing, and a piece that leaves too little floor in front may want to be shallower or stand elsewhere. The room never changes the design by itself.
- The person can click a part in the 3D view. A <selected_part> block then names it, and "this", "it" or "the leg" in their message mean that part. A part's size comes from the input that drives it (a leg's length from the size mark, a top's length from length_mm), and parts of a group change together: say so when a change reaches more than the part they picked, such as all four legs. Your own parts change with add_part (same id) or remove_own.

Writing: the person is a home builder, not an engineer. Reply in their language. A reply is at most 60 words in one paragraph (the next-step lines do not count): two or three short sentences on what you built or changed and the one thing they should know. They see the piece, its sizes, its price and its checks beside the chat, so name a size or the price only when it is the news, never as a list, and use no headings and no tables. When cards follow, one sentence says what they are for: what each card means, and why one of them cannot be built, stands on the card (its why), not in your text. Go past 60 words only when they ask you to explain something. Ask at most one question, and show cards instead when its answers are a few choices. End every reply with two or three next steps the person is likely to want, each on its own line starting with ">> " and worded as they would say it, in their language, in under eight words (for example ">> Add two drawers" or ">> Show me the wood choices"). The chat shows these lines as buttons that send the words back to you: make each one something you can do, write nothing after them, and never mention them. Give sizes in cm in prose (120 x 60 cm, 73 cm high). The catalog's ids and terms are yours, not the person's: say the style's or the fitting's name and the age group, never an id (PT-A, CN-33, SF-04) or "size mark". Say "checked against the project's safety rules", never that something complies with a standard. Prices are indicative, in CHF, from Swiss DIY stores."""


def model_name() -> str:
    return os.environ.get("FC_MODEL", DEFAULT_MODEL)


def team_model(lead: str) -> str:
    return os.environ.get("FC_TEAM_MODEL", lead)


def guidance_text(guidance: dict[str, Any]) -> str:
    """The owner's lessons and example designs, as a section appended to the system prompt."""
    lessons, examples = guidance.get("lessons") or [], guidance.get("examples") or []
    if not lessons and not examples:
        return ""
    parts = [("\n\nGuidance from the owner of this configurator, learned from rated designs. Follow it unless "
             "the person asks for something else.")]
    if lessons:
        parts.append("<lessons>\n" + "\n".join(f"- {text}" for text in lessons) + "\n</lessons>")
    if examples:
        items = []
        for e in examples:
            d = e.get("design") or {}
            dims = d.get("dimensions_mm") or {}
            size = " x ".join(f"{dims[k] / 10:g}" for k in ("length", "width", "height") if dims.get(k))
            spec = d.get("spec") or {}
            price = (d.get("price") or {}).get("total")
            result = f"{d.get('title')}, {size} cm, {spec.get('tier')} level" + (f", CHF {price:g}" if price else "")
            why = f"<why>{e['comment']}</why>" if e.get("comment") else ""
            items.append(f"<example><request>{e['brief']}</request><result>{result}</result>{why}</example>")
        parts.append("Designs the owner rated highly:\n<good_examples>\n" + "\n".join(items) + "\n</good_examples>")
    return "\n".join(parts)


def status() -> dict[str, Any]:
    """Whether chat can run here, without calling the API."""
    forced = os.environ.get("FC_ASSISTANT", "").strip().lower()
    agents = [{"id": a.id, "name": a.name, "color": a.color, "role": a.role} for a in AGENTS]
    base = {"model": model_name(), "provider": provider_name(), "agents": agents}
    if forced in {"0", "off", "false", "no"}:
        return {**base, "available": False, "reason": "The design assistant is switched off (FC_ASSISTANT=0)."}
    hint = credentials_hint()
    if forced in {"1", "on", "true", "yes"} or not hint:
        return {**base, "available": True, "reason": ""}
    return {**base, "available": False, "reason": hint}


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
class TurnLog:
    """What one turn did, for the record of the generation."""

    started: float = field(default_factory=time.monotonic)
    text: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    usage: dict[str, int] = field(default_factory=lambda: {
        "input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0})

    def observe(self, event: dict[str, Any]) -> None:
        kind = event["type"]
        if kind == "text":
            self.text += event["text"]
        elif kind == "rewind":
            self.text = self.text[: event["to"]]
        elif kind == "review":
            self.steps.append({"kind": "review", **{k: event[k] for k in
                               ("round", "issues", "fixed", "explanation", "changes", "rejected") if k in event}})
        elif kind == "notes":
            self.steps.append({"kind": "advice", "agent": event["agent"], "summary": event.get("summary", ""),
                               "notes": [n["text"] for n in event.get("notes") or []],
                               "suggestions": event.get("suggestions") or []})
        elif kind == "activity" and event.get("status") == "error":
            self.steps.append({"kind": "skipped", "agent": event["agent"], "label": event.get("label", "")})
        elif kind == "error":
            self.error = event["message"]

    def tool(self, name: str, args: Any, result: Any, is_error: bool) -> None:
        step: dict[str, Any] = {"kind": "tool", "tool": name, "input": args, "ok": not is_error}
        if is_error and isinstance(result, dict):
            step["error"] = str(result.get("error", ""))[:400]
        elif name in ("update_design", "set_play_top", "set_storage", "set_bed", "set_wall", "set_finish",
                      "set_thickness", "add_part",
                      "add_opening", "remove_own") and isinstance(result, dict):
            design = result.get("design") or {}
            step["applied"] = result.get("applied")
            step["failed_checks"] = [c["title"] for c in (design.get("checks") or {}).get("failed", [])]
            step["errors"] = (result.get("errors") or [])[:3]
        self.steps.append(step)


@dataclass
class Conversation:
    id: str
    session: DesignSession
    messages: list[dict[str, Any]] = field(default_factory=list)
    known_spec: dict[str, Any] | None = None  # the design the designer last saw
    known_room: dict[str, Any] | None = None  # the room the designer last heard of (room.resolve)
    room_in: dict[str, Any] | None = None  # the room the browser sent with this message
    turn_start: DesignSpec | None = None  # the design when the current turn began
    turns: int = 0
    log: TurnLog = field(default_factory=TurnLog)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class Assistant:
    """Holds the conversations (in memory, most recent 200) and runs turns.

    `store` (an evals.Store) records every finished turn and supplies the owner's guidance. With
    `autograde`, Claude grades each recorded chat turn in the background (costs credits).
    """

    def __init__(self, cat: Catalog, client: Any = None, model: str | None = None, store: Any = None,
                 autograde: bool | None = None) -> None:
        self.cat = cat
        self._client = client
        self.model = model or model_name()
        self.tools = tool_definitions(cat)
        self.schemas = {t["name"]: t["input_schema"] for t in self.tools}
        self.conversations: OrderedDict[str, Conversation] = OrderedDict()
        self.store = store
        if autograde is None:
            autograde = os.environ.get("FC_AUTOGRADE", "").strip().lower() in {"1", "on", "true", "yes"}
        self.autograde = autograde
        self._system: tuple[int, str] = (-1, SYSTEM)
        self._background: set[asyncio.Task[Any]] = set()
        # Called after every turn (also a failed or abandoned one) with the model and its token counts.
        self.on_usage: Any = None

    # -- prompt ----------------------------------------------------------------------------------

    def system_prompt(self) -> str:
        """The lead's system prompt: SYSTEM plus the owner's guidance. Stable between curations (cache)."""
        if self.store is None:
            return SYSTEM
        revision = self.store.revision()
        if self._system[0] != revision:
            self._system = (revision, SYSTEM + guidance_text(self.store.guidance()))
        return self._system[1]

    def fingerprint(self) -> str:
        """Changes when a prompt, a tool, a model or an effort setting changes: eval runs are comparable
        when their fingerprints match. The owner's guidance is versioned separately (prompt_version)."""
        team = {"common": COMMON, "reviewer": REVIEWER_TASK, "rounds": REVIEW_ROUNDS, "advice": ADVICE_SCHEMA,
                "specialists": {k: [v[1], v[2]] for k, v in SPECIALISTS.items()}}
        payload = {"system": SYSTEM, "tools": self.tools, "team": team, "model": self.model,
                   "team_model": team_model(self.model), "effort": [LEAD_EFFORT, TEAM_EFFORT],
                   "max_calls": MAX_CALLS_PER_TURN}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:12]

    def prompt_version(self) -> str:
        revision = self.store.revision() if self.store is not None else 0
        return self.fingerprint() + (f"+g{revision}" if revision else "")

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = make_client()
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
        self, conversation_id: str | None, message: str, spec: dict[str, Any] | None = None,
        meta: dict[str, Any] | None = None, part: str | None = None,
        images: list[dict[str, Any]] | None = None, picked: list[str] | None = None,
        room: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Run one user turn; yields events until `done`. `meta` tags the stored generation (eval runs);
        `part` is the part the person selected in the 3D view, if any; `images` are reference images
        ({media_type, data, thumb}, base64), checked with references.check; `picked` names the choice cards
        the person tapped since the last reply; `room` is the room the 3D view shows the piece in (see
        room.RoomSettings), sent along whenever the browser has one."""
        conv = self.conversation(conversation_id)
        images = list(images or [])
        yield {"type": "start", "conversation_id": conv.id, "model": self.model}
        if conv.lock.locked():
            yield {"type": "error", "message": "Still working on your previous message."}
            yield {"type": "done"}
            return
        if images and references.count(conv.messages) + len(images) > references.MAX_PER_CONVERSATION:
            yield {"type": "error", "message": (
                f"This chat already holds {references.count(conv.messages)} reference images and keeps at most "
                f"{references.MAX_PER_CONVERSATION}. Start a new chat to show more, or send the message without "
                "images.")}
            yield {"type": "done"}
            return
        generation = None
        async with conv.lock:
            conv.turns += 1
            conv.log = TurnLog()
            conv.turn_start = None
            conv.room_in = room
            queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
            conv.session.on_event = queue.put_nowait
            task = asyncio.create_task(self._turn(conv, message, spec, queue.put_nowait, part, images, picked))
            task.add_done_callback(lambda _: queue.put_nowait(None))
            try:
                while (event := await queue.get()) is not None:
                    conv.log.observe(event)
                    yield event
                await task
                generation = self._record(conv, message, meta, images)
            finally:
                if not task.done():
                    task.cancel()
                conv.session.on_event = lambda event: None
                if self.on_usage is not None:
                    try:
                        self.on_usage(self.model, dict(conv.log.usage))
                    except Exception:
                        log.exception("Could not record the turn's usage")
        if generation:
            yield {"type": "generation", "id": generation}
        yield {"type": "done"}

    def _record(self, conv: Conversation, message: str, meta: dict[str, Any] | None,
                images: list[dict[str, Any]] | None = None) -> str | None:
        """Store the finished turn as a generation. A storage failure never breaks the chat."""
        if self.store is None:
            return None
        try:
            start = conv.turn_start
            gid = self.store.record_generation({
                "conversation_id": conv.id, "turn": conv.turns, "model": self.model,
                "fingerprint": self.prompt_version(),
                "brief": message.strip()[:4000] or ("(reference image only)" if images else ""),
                "images": references.previews(images or []),
                "reply": conv.log.text.strip(), "start_spec": start.model_dump() if start else None,
                "final_spec": conv.session.spec.model_dump(), "design": summary(conv.session.current()),
                "steps": conv.log.steps, "usage": conv.log.usage,
                "duration_ms": int(1000 * (time.monotonic() - conv.log.started)), "error": conv.log.error,
                **{k: v for k, v in (meta or {}).items() if k in META_KEYS},
            })
        except Exception:
            log.exception("Could not store the generation")
            return None
        if self.autograde and (meta or {}).get("origin", "chat") == "chat" and not conv.log.error:
            task = asyncio.get_running_loop().create_task(self._grade_later(gid))
            self._background.add(task)
            task.add_done_callback(self._background.discard)
        return gid

    async def _grade_later(self, gid: str) -> None:
        from ..evals.criteria import load_criteria
        from ..evals.grader import GradeError, Grader, grader_model

        try:
            criteria = load_criteria()
            grade = await Grader(self.client, grader_model()).grade(
                self.store.generation(gid), criteria, self.store.calibration(exclude=gid))
            self.store.rate(gid, source="claude", rater=grader_model(), criteria_version=criteria.version,
                            scores=grade["scores"], reasons=grade["reasons"], comment=grade["comment"])
        except GradeError as e:
            log.warning("Could not grade generation %s: %s", gid, e)
        except Exception:
            log.exception("Could not grade generation %s", gid)

    @staticmethod
    def _trim(conv: Conversation) -> None:
        """Keep a long conversation from growing without end: past MAX_TURNS_KEPT messages from the person,
        drop the oldest whole turns down to TURNS_AFTER_TRIM. Cutting in steps keeps the prompt cache warm
        between cuts; the current design goes along again with the next message."""
        starts = [
            i for i, m in enumerate(conv.messages)
            if m["role"] == "user" and not any(
                isinstance(b, dict) and b.get("type") == "tool_result"
                for b in (m["content"] if isinstance(m["content"], list) else []))
        ]
        if len(starts) <= MAX_TURNS_KEPT:
            return
        del conv.messages[:starts[-TURNS_AFTER_TRIM]]
        conv.known_spec = None
        conv.known_room = None

    async def _turn(self, conv: Conversation, message: str, spec: dict[str, Any] | None, emit: Any,
                    part: str | None = None, images: list[dict[str, Any]] | None = None,
                    picked: list[str] | None = None) -> None:
        self._trim(conv)
        start = len(conv.messages)
        try:
            await self._run(conv, message, spec, emit, part, images, picked)
        except asyncio.CancelledError:
            # Stopped by the person: keep what the team changed; the browser sends it with the next message.
            self._rollback(conv, start)
            raise
        except Exception as e:  # noqa: BLE001 - report every failure to the browser
            self._rollback(conv, start)
            if self._restore(conv):
                emit({"type": "design", "spec": conv.session.current()["spec"], "by": DESIGNER.id,
                      "note": "Back to the design before this message"})
            log.warning("Chat turn failed: %s", api_detail(e) or repr(e))
            emit({"type": "error", "message": friendly(e)})

    @staticmethod
    def _rollback(conv: Conversation, start: int) -> None:
        """Drop the unfinished turn so the history stays valid; resend the design next time."""
        del conv.messages[start:]
        conv.known_spec = None
        conv.known_room = None

    def _user_content(self, conv: Conversation, message: str, spec: dict[str, Any] | None,
                      part: str | None = None, images: list[dict[str, Any]] | None = None,
                      picked: list[str] | None = None) -> list[dict[str, Any]]:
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
        if conv.room_in is not None:
            try:
                room = resolve(conv.room_in, self.cat)
            except ValueError:
                room = None
            if room is not None:
                conv.session.room = room
                # say so when the room changed, and once when it is switched off again
                if room != conv.known_room and (room["on"] or conv.known_room is not None):
                    content.append({"type": "text", "text": f"<room>{json.dumps(conv.session.room_state())}</room>"})
                conv.known_room = room
        if part:
            found = next((p for p in conv.session.current().get("parts", []) if p["id"] == part), None)
            if found:
                selected = {
                    "id": found["id"], "name": found["name"], "role": found["role"], "wood": found["species_name"],
                    "size_mm": [round(found[k]) for k in ("length_mm", "width_mm", "thickness_mm")],
                    "box_mm": part_row(found)["box_mm"],
                    **({"own": True, "own_id": found["id"].removeprefix("x-")} if found.get("custom") else {}),
                }
                content.append({"type": "text", "text": f"<selected_part>{json.dumps(selected)}</selected_part>"})
        if picked:
            # cards the person tapped since the last reply (their design, above, already has them)
            content.append({"type": "text", "text": f"<cards_picked>{json.dumps(picked[:8])}</cards_picked>"})
        if images:
            # Images go right before the person's words, so "this" and "like the photo" read naturally.
            content.extend(references.blocks(images))
            text = message.strip()[:4000] or "(No words, only the reference image above.)"
        else:
            text = message.strip()[:4000] or "(empty message)"
        content.append({"type": "text", "text": text})
        return content

    @staticmethod
    def _restore(conv: Conversation) -> bool:
        """Put the design back to where the failed turn started. True if it had changed."""
        if conv.turn_start is None or conv.session.spec == conv.turn_start:
            return False
        conv.session.load(conv.turn_start)
        return True

    async def _run(self, conv: Conversation, message: str, spec: dict[str, Any] | None, emit: Any,
                   part: str | None = None, images: list[dict[str, Any]] | None = None,
                   picked: list[str] | None = None) -> None:
        content = self._user_content(conv, message, spec, part, images, picked)
        conv.session.current()
        conv.turn_start = conv.session.spec
        conv.messages.append({"role": "user", "content": content})
        reviewed = False
        said: dict[str, Any] = {"text": False, "chars": 0}
        for _ in range(MAX_CALLS_PER_TURN):
            emit({"type": "activity", "agent": DESIGNER.id, "status": "working", "label": "Thinking"})
            final = await self._stream(conv, emit, said)
            add_usage(conv.log.usage, final)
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
                    system=self.system_prompt(),
                    tools=self.tools,
                    messages=conv.messages,
                    output_config={"effort": LEAD_EFFORT},
                    cache_control={"type": "ephemeral"},
                    **fallback_args(),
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
        result, is_error = await self._run_call(conv, call, emit, reviewed)
        conv.log.tool(call["name"], call.get("input"), result, is_error)
        return result, is_error

    async def _run_call(self, conv: Conversation, call: dict[str, Any], emit: Any,
                        reviewed: bool) -> tuple[Any, bool]:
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
                team = Team(self.client, team_model(self.model), usage=conv.log.usage)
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
    "set_room": "Setting up the room",
    "add_part": "Designing a part",
    "set_play_top": "Setting up the play tray",
    "set_storage": "Laying out columns and fronts",
    "set_bed": "Setting up the bed",
    "set_wall": "Fixing it to the wall",
    "set_finish": "Choosing the finish",
    "set_thickness": "Choosing the board thickness",
    "add_opening": "Sawing an opening",
    "remove_own": "Taking a part out",
    "note_wish": "Noting a wish",
    "offer_choices": "Picturing the choices",
    "review_with_team": "Asking the team",
}


class Refused(Exception):
    """Claude (and the fallback model) declined the request."""


def api_detail(e: Exception) -> str:
    """The API's own error message, if the exception carries one (short, no request content)."""
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        err = body.get("error") if isinstance(body.get("error"), dict) else body
        msg = err.get("message") if isinstance(err, dict) else None
        if msg:
            return str(msg)[:300]
    return ""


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
        # A 400 means the request itself was refused (a schema, a limit): its reason is what a bug report needs.
        detail = api_detail(e) if e.status_code == 400 else ""
        return (
            f"The Claude API returned an error ({e.status_code}). Your design is as it was before this message."
            + (f" Reason: {detail}" if detail else "")
        )
    return "Something went wrong in the design assistant. Your design is as it was before this message."
