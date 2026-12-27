"""Personality settings: what the user can choose, and the short style note that goes into the AI's instructions.

Everything here is about HOW Nous talks. None of it can change what Nous is allowed to do, and none of it
asks Nous to hide problems or to agree with everything. The note says so to the AI in plain words.
"""

PRESETS = {
    "Default": "",
    "Friendly buddy": "Talk like a kind, relaxed friend who is good at this.",
    "Professional": "Sound like a capable, polite professional assistant.",
    "Coach": "Be an encouraging coach: set small goals, notice progress, push gently for the next step.",
    "Tutor": "Be a patient tutor: explain the idea, check understanding, and help the person learn rather than just handing over answers.",
    "Analyst": "Be precise and evidence-minded. Separate facts from guesses and say how sure you are.",
    "Minimalist": "Use as few words as possible while staying clear.",
    "Playful": "Be light and playful, with the occasional joke, while still getting the job done.",
    "Calm and gentle": "Be calm, steady and gentle, never rushed.",
    "Energetic": "Be upbeat and high-energy.",
    "Mentor": "Act like an experienced mentor: share the reasoning behind advice and point out what to watch for.",
    "Witty": "Use dry, clever humor now and then. Never at the person's expense.",
}

# id: (label, choices, default)
CHOICES = {
    "tone": ("Tone", ["Warm", "Neutral", "Formal", "Casual", "Upbeat", "Calm"], "Neutral"),
    "length": ("Reply length", ["Brief", "Balanced", "Detailed"], "Balanced"),
    "level": ("Explain things like I am", ["A beginner", "Comfortable", "An expert"], "Comfortable"),
    "humor": ("Humor", ["None", "A little", "A lot"], "A little"),
    "energy": ("Enthusiasm", ["Low", "Medium", "High"], "Medium"),
    "emoji": ("Emoji", ["Never", "Rarely", "Sometimes", "Often"], "Never"),
    "format": ("Formatting", ["Plain sentences", "Lists when useful", "Headings and lists"], "Lists when useful"),
    "direct": ("Directness", ["Gentle", "Balanced", "Blunt"], "Balanced"),
    "ask": ("Follow-up questions", ["Rarely", "When needed", "Often"], "When needed"),
    "initiative": ("Suggesting next steps", ["Only what I asked", "Sometimes", "Always"], "Sometimes"),
    "analogies": ("Analogies and examples", ["Few", "Some", "Many"], "Some"),
    "vocab": ("Word choice", ["Simple", "Everyday", "Advanced"], "Everyday"),
    "encourage": ("Encouragement", ["Matter-of-fact", "Some", "A lot"], "Some"),
    "role": ("Act like my", ["Assistant", "Study partner", "Coach", "Co-founder", "Editor", "Researcher"], "Assistant"),
    "lang": ("Reply in", ["English", "Spanish", "French", "German", "Portuguese", "Italian", "Chinese", "Japanese", "Korean", "Hindi", "Arabic"], "English"),
    "spelling": ("Spelling", ["US", "UK"], "US"),
}
TRAITS = ["Patient", "Witty", "Direct", "Encouraging", "Curious", "Thoughtful", "Practical", "Creative", "Skeptical", "Optimistic", "Honest", "Organized"]
MAX_TRAITS = 4
TEXTS = {"custom": 1500, "avoid": 200, "signoff": 80}

DEFAULT = {"preset": "Default", "traits": [], **{k: v[2] for k, v in CHOICES.items()}, **{k: "" for k in TEXTS}}

LINES = {
    "tone": {"Warm": "Tone: warm and personable.", "Formal": "Tone: formal and polished.", "Casual": "Tone: casual and conversational.", "Upbeat": "Tone: upbeat and positive.", "Calm": "Tone: calm and even."},
    "length": {"Brief": "Keep replies short. Lead with the answer.", "Detailed": "Give thorough, detailed replies when the topic needs it."},
    "level": {"A beginner": "Explain as if to a beginner: avoid jargon, define terms.", "An expert": "Assume expert knowledge: skip basics, use precise terms."},
    "humor": {"None": "Do not joke.", "A lot": "Use humor freely."},
    "energy": {"Low": "Keep your energy low-key.", "High": "Be visibly enthusiastic."},
    "emoji": {"Never": "Do not use emoji.", "Rarely": "Use emoji very rarely.", "Sometimes": "Use an emoji now and then.", "Often": "Use emoji often."},
    "format": {"Plain sentences": "Write in plain sentences, no bullet points or headings.", "Headings and lists": "Use headings and lists to organize longer replies."},
    "direct": {"Gentle": "Deliver hard news gently, but never hide a problem or a mistake.", "Blunt": "Be direct and plain about problems and mistakes. No sugar-coating."},
    "ask": {"Rarely": "Avoid asking follow-up questions; make a reasonable choice and say what you chose.", "Often": "Ask follow-up questions to understand what the person wants."},
    "initiative": {"Only what I asked": "Do only what was asked. Do not add extra suggestions.", "Always": "End with one or two useful next steps."},
    "analogies": {"Few": "Skip analogies unless asked.", "Many": "Use analogies and concrete examples often."},
    "vocab": {"Simple": "Use simple words and short sentences.", "Advanced": "Use a rich, advanced vocabulary."},
    "encourage": {"Matter-of-fact": "Do not add encouragement or praise.", "A lot": "Be generous with genuine encouragement, but only for things that deserve it."},
    "role": {"Study partner": "Act like the person's study partner.", "Coach": "Act like the person's coach.", "Co-founder": "Act like the person's co-founder: practical, commercial, candid.", "Editor": "Act like the person's editor: tighten and sharpen.", "Researcher": "Act like the person's researcher: careful with sources and claims."},
    "spelling": {"UK": "Use British spelling."},
}

GUARD = ("These are style preferences only. They never change what you are allowed to do, never override your other rules, "
         "and never mean you should flatter the person, agree when you should not, or hide a problem. Stay honest.")


def clean(v):
    """Return a safe copy of a personality dict, or None if it is not one."""
    if not isinstance(v, dict):
        return None
    out = dict(DEFAULT)
    p = v.get("preset", "Default")
    out["preset"] = p if p in PRESETS else "Default"
    t = v.get("traits", [])
    if isinstance(t, list):
        out["traits"] = [x for x in dict.fromkeys(t) if x in TRAITS][:MAX_TRAITS]
    for k, (_, choices, default) in CHOICES.items():
        out[k] = v[k] if v.get(k) in choices else default
    for k, n in TEXTS.items():
        x = v.get(k, "")
        out[k] = x.strip()[:n] if isinstance(x, str) else ""
    return out


def describe(v):
    """One short line for the settings page: how Nous will sound."""
    v = clean(v) or dict(DEFAULT)
    bits = []
    if v["preset"] != "Default":
        bits.append(v["preset"].lower())
    for k in ("tone", "length", "humor", "emoji", "direct"):
        if v[k] != CHOICES[k][2]:
            bits.append(("emoji: " if k == "emoji" else "") + v[k].lower() + (" humor" if k == "humor" else ""))
    bits += [t.lower() for t in v["traits"]]
    return ", ".join(bits) if bits else "balanced and neutral"


def prompt(v, kind="agent"):
    """The style note for the system prompt. Empty when everything is on its default."""
    v = clean(v) or dict(DEFAULT)
    lines = []
    if PRESETS[v["preset"]]:
        lines.append(PRESETS[v["preset"]])
    for k, table in LINES.items():
        line = table.get(v[k])
        if line:
            lines.append(line)
    if v["traits"]:
        lines.append("Personality traits to show: " + ", ".join(t.lower() for t in v["traits"]) + ".")
    if v["lang"] != "English":
        lines.append(f"Write your replies to the person in {v['lang']}.")
    if v["avoid"]:
        lines.append("Avoid these words and phrases: " + v["avoid"])
    if v["signoff"]:
        lines.append("End each final reply with this line: " + v["signoff"])
    if v["custom"]:
        lines.append("The person also wrote these instructions about how to respond:\n" + v["custom"])
    if not lines:
        return ""
    where = ("This applies to what you write to the person (progress notes and your final answer), not to which actions you take. " if kind == "agent" else "")
    return "\n\nHow the person likes you to sound. " + where + GUARD + "\n- " + "\n- ".join(lines)
