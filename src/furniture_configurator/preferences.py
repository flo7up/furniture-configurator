"""Build preferences and hardware picks: choose each joint's connection, and say what stays.

A joint uses the template's connection or one of its alternatives. The person can pick one outright
(spec.hardware, e.g. a leather pull instead of the wooden knob); that pick always wins. Otherwise a build
preference (preferences.yaml) avoids connections with one property: metal fittings, a fitting from a
second shop, a power tool, or a tool tier above T0. The default connection and the alternatives are
scored by the active preferences they break, an earlier preference in preferences.yaml outweighing all
later ones together; the lowest score wins and the default stays on a tie. Joints that still break a
preference are reported with the template's keep_note, or as the person's own pick.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .catalog import Catalog
from .models import Connection, DesignTemplate, JointSpec, Shop


def stocked(component: str, shop: Shop) -> bool:
    """True when the shop sells the component. `{length}`-style templates match any filled-in value."""
    if "{" not in component:
        return any(s.component == component for s in shop.items)
    head = component.split("{", 1)[0]
    return any(s.component and s.component.startswith(head) for s in shop.items)


def breaks(conn: Connection, pref_ids: list[str], cat: Catalog, shop: Shop) -> list[str]:
    """The active preferences this connection breaks."""
    test = {
        "metal": lambda: conn.metal,
        "power_tools": lambda: conn.power_tools,
        "above_t0": lambda: conn.tool_tier != "T0",
        "other_shop": lambda: not all(stocked(h.component, shop) for h in conn.hardware),
    }
    return [pid for pid in pref_ids if test[cat.preferences[pid].avoid]()]


@dataclass
class Change:
    joint: str
    label: str
    was: str  # connection id
    now: str
    was_name: str
    now_name: str
    because: list[str]  # preference ids the change satisfies


@dataclass
class Kept:
    joint: str
    label: str
    connection: str
    name: str
    against: list[str]  # preference ids it still breaks
    note: str


@dataclass
class Choices:
    active: list[str]
    joints: dict[str, JointSpec]
    changes: list[Change] = field(default_factory=list)
    kept: list[Kept] = field(default_factory=list)
    picked: dict[str, str] = field(default_factory=dict)  # joint -> connection the person picked


def offered(template: DesignTemplate, joint: str) -> list[JointSpec]:
    """The connections a joint can use: the template's own first, then its alternatives."""
    return [template.joints[joint], *template.alternatives.get(joint, [])]


def resolve(
    template: DesignTemplate, pref_ids: list[str], cat: Catalog, shop: Shop, picks: dict[str, str] | None = None,
) -> Choices:
    joints = dict(template.joints)
    out = Choices(active=list(pref_ids), joints=joints)
    picks = {k: v for k, v in (picks or {}).items() if k in template.joints}
    if not pref_ids and not picks:
        return out
    order = list(cat.preferences)
    weight = {p: 2 ** (len(order) - order.index(p)) for p in pref_ids}

    def score(j: JointSpec) -> int:
        return sum(weight[p] for p in breaks(cat.connections[j.connection], pref_ids, cat, shop))

    for name, default in template.joints.items():
        options = offered(template, name)
        label = cat.joint_labels.get(name, name.replace("_", " ").capitalize())
        pick = next((j for j in options if j.connection == picks.get(name)), None)
        if pick is not None:
            joints[name] = pick.model_copy(update={"keep_note": pick.keep_note or default.keep_note})
            out.picked[name] = pick.connection
            left = breaks(cat.connections[pick.connection], pref_ids, cat, shop)
            if left:
                conn = cat.connections[pick.connection]
                out.kept.append(Kept(name, label, conn.id, conn.connection, left, "You picked it yourself."))
            continue
        if not pref_ids:
            continue
        _, _, best = min(((score(j), k, j) for k, j in enumerate(options)), key=lambda x: (x[0], x[1]))
        if best is not default:
            # keep the default's note: it explains the joint, whichever connection makes it
            joints[name] = best.model_copy(update={"keep_note": best.keep_note or default.keep_note})
            was, now = cat.connections[default.connection], cat.connections[best.connection]
            before = set(breaks(was, pref_ids, cat, shop))
            after = set(breaks(now, pref_ids, cat, shop))
            out.changes.append(
                Change(name, label, was.id, now.id, was.connection, now.connection,
                       [p for p in pref_ids if p in before - after])
            )
        left = breaks(cat.connections[joints[name].connection], pref_ids, cat, shop)
        if left:
            conn = cat.connections[joints[name].connection]
            note = joints[name].keep_note
            # an option that would satisfy what is left, ruled out by a setting that counts more
            other = next((j for j in options if not set(left) & set(breaks(cat.connections[j.connection], pref_ids, cat, shop))), None)
            if other is not None:
                o = cat.connections[other.connection]
                needs = " and ".join(cat.preferences[p].avoids for p in breaks(o, pref_ids, cat, shop))
                what = o.connection.lower()
                note = f"{'An' if what[0] in 'aeiou' else 'A'} {what} would avoid {cat.preferences[left[0]].avoids}, but it needs {needs}."
            elif not note:
                avoids = " or ".join(cat.preferences[p].avoids for p in left)
                note = f"The catalog has no way to make this joint without {avoids} yet."
            out.kept.append(Kept(name, label, conn.id, conn.connection, left, note))
    return out


def used(choices: Choices, joint_kinds: set[str]) -> Choices:
    """Only the changes and kept joints the assembly actually has (no drawer joints on a table without drawers)."""
    return Choices(
        active=choices.active, joints=choices.joints,
        changes=[c for c in choices.changes if c.joint in joint_kinds],
        kept=[k for k in choices.kept if k.joint in joint_kinds],
        picked={j: c for j, c in choices.picked.items() if j in joint_kinds},
    )
