"""Nous permission rules.

Two layers:
1. check_action: rules the code can enforce on every raw action (hard limits).
2. check_approval: the agent must call `request_approval` before a consequential
   step (buy, send, post, delete). The model decides when a step is consequential,
   so this layer is a safety net, not a guarantee. Use `careful` mode when testing.
"""
import re
from dataclasses import dataclass

from settings import Settings


@dataclass
class Decision:
    verdict: str   # "allow" | "ask" | "deny"
    reason: str = ""


_CARD_RE = re.compile(r"(?:\d[ -]?){13,19}")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def looks_like_card_number(text: str) -> bool:
    for m in _CARD_RE.finditer(text or ""):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return True
    return False


DENY_KEYS = {"ctrl+alt+delete", "ctrl+alt+del"}
ASK_KEYS = {"alt+f4", "super+r", "super+x", "win+r", "win+x", "cmd+q", "command+q", "cmd+option+esc", "command+option+esc", "cmd+alt+esc", "command+alt+esc", "cmd+shift+q", "command+shift+q"}


def check_action(name: str, inp: dict, s: Settings) -> Decision:
    """Rules applied to every computer action before it runs."""
    if name in ("screenshot", "zoom", "cursor_position", "mouse_move", "wait"):
        return Decision("allow")
    if name == "type" and looks_like_card_number(inp.get("text", "")):
        return Decision("deny", "Nous never types card numbers. Use hand_to_user so the user enters it.")
    if name == "key":
        combo = (inp.get("text") or "").lower().replace(" ", "")
        if combo in DENY_KEYS:
            return Decision("deny", "That key combination is blocked.")
        if combo in ASK_KEYS:
            return Decision("ask", f"Key combination {combo} can close windows or run programs.")
    if s.careful:
        return Decision("ask", f"Careful mode: approve {name} {inp}?")
    return Decision("allow")


def check_approval(kind: str, amount, s: Settings) -> Decision:
    """Rules for the agent's own request_approval calls."""
    if kind == "purchase":
        if s.purchases == "always_allow":
            return Decision("allow", "The user allows purchases without asking. Card details still need the user.")
        if s.purchases == "never_allowed":
            return Decision("deny", "Blocked by the user's settings (Spend money is set to Never). This is a setting, not a live answer. Do not buy; tell the user it was blocked by their settings.")
        if s.purchases == "cap" and amount is not None and 0 < amount <= s.buy_cap:
            return Decision("allow", f"Within the ${s.buy_cap:.2f} cap.")
        return Decision("ask", "Purchase needs the user's approval.")
    if kind == "send_message":
        if s.send_message == "drafts_only":
            return Decision("deny", "The user allows drafts only. Save it as a draft and do not send.")
        if s.send_message == "never_ask":
            return Decision("allow", "The user allows sending without asking.")
        return Decision("ask", "Sending needs the user's approval.")
    if kind == "post_public":
        if s.post_public == "never_allowed":
            return Decision("deny", "Blocked by the user's settings (posting is set to Never). This is a setting, not a live answer. Do not post; tell the user it was blocked by their settings.")
        return Decision("ask", "Posting publicly needs the user's approval.")
    if kind == "delete":
        if s.delete == "always_allow":
            return Decision("allow", "The user allows deleting without asking.")
        if s.delete == "never_allowed":
            return Decision("deny", "Blocked by the user's settings (Delete files is set to Never). This is a setting, not a live answer. Do not delete; tell the user it was blocked by their settings.")
        return Decision("ask", "Deleting needs the user's approval.")
    # Anything else the agent flags as consequential: always ask.
    return Decision("ask", "The agent flagged this step as consequential.")
