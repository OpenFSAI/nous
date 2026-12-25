"""Nous settings: the user's answers to the first-run questions.

Defaults are the safest option. Everything can be changed later by re-running
`python nous.py --setup` or editing nous_settings.json.
"""
import json
import os
from dataclasses import dataclass, asdict

SETTINGS_FILE = "nous_settings.json"


@dataclass
class Settings:
    purchases: str = "always_ask"      # always_ask | cap | never_allowed
    buy_cap: float = 0.0               # dollars; only used when purchases == "cap"
    send_message: str = "always_ask"   # always_ask | drafts_only | never_ask
    post_public: str = "always_ask"    # always_ask | never_allowed
    delete: str = "always_ask"         # always_ask | never_allowed
    careful: bool = False              # True = approve every single action
    max_steps: int = 40                # hard stop on how many model turns one task may use
    model: str = "claude-fable-5-2"
    effort: str = "medium"             # low | medium | high | xhigh | max (how hard the model thinks)
    log_days: int = 30
    max_cost_usd: float = 3.0          # stop a task once its estimated API cost passes this
    trim_history: bool = False         # drop old screenshots from history (breaks signed thinking blocks; keep off)
    keep_screenshots: int = 3          # older screenshots are dropped from the history to save money


def load(path: str = SETTINGS_FILE) -> Settings:
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        known = {k: v for k, v in data.items() if k in Settings.__dataclass_fields__}
        return Settings(**known)
    return Settings()


def save(s: Settings, path: str = SETTINGS_FILE) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(asdict(s), f, indent=2)


def _choose(question: str, options: list, default: str) -> str:
    print(f"\n{question}")
    for i, o in enumerate(options, 1):
        tag = "  (default)" if o == default else ""
        print(f"  {i}. {o}{tag}")
    raw = input("Choose a number, or press Enter for the default: ").strip()
    if raw.isdigit() and 1 <= int(raw) <= len(options):
        return options[int(raw) - 1]
    return default


def run_setup(path: str = SETTINGS_FILE) -> Settings:
    s = load(path)
    print("Nous first-run setup. Press Enter on any question to keep the safe default.")
    s.purchases = _choose("Should Nous ask before buying anything?",
                          ["always_ask", "cap", "never_allowed"], "always_ask")
    if s.purchases == "cap":
        raw = input("Spending cap in dollars (Nous buys without asking up to this): ").strip()
        try:
            s.buy_cap = max(0.0, float(raw))
        except ValueError:
            s.buy_cap = 0.0
    s.send_message = _choose("Should Nous ask before sending email or messages?",
                             ["always_ask", "drafts_only", "never_ask"], "always_ask")
    s.post_public = _choose("Should Nous ask before posting anything publicly?",
                            ["always_ask", "never_allowed"], "always_ask")
    s.delete = _choose("Should Nous ask before deleting files or data?",
                       ["always_ask", "never_allowed"], "always_ask")
    s.careful = _choose("Approve every single click and keystroke? (recommended while testing)",
                        ["no", "yes"], "no") == "yes"
    save(s, path)
    print(f"\nSaved to {path}.")
    return s
