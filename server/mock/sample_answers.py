"""Hand-written answers for the built-in sample mixer screenshot.

Without a Gemini key, a question about the sample screen is matched to one of
these intents by keywords (English and Hinglish), and the answer is spoken in
the user's language. Every step names an element of ``sample.ELEMENTS``, so its
box always matches the picture. Between them the intents use every mark the web
canvas draws.
"""

from __future__ import annotations

import re

from server.mock.sample import CHANNELS, ELEMENTS, TEMPO


def _say(english, hinglish, hindi):
    return {"english": english, "hinglish": hinglish, "hindi": hindi}


def _step(element, mark, say, write=None, label=""):
    return {"element": element, "mark": mark, "say": say, "write": write, "label": label}


def _bass_soft(ch):
    return "instructing", [
        _step(f"strip:{ch}", "circle", _say(f"This is your {ch} channel.", f"Yeh aapka {ch} channel hai.", f"यह आपका {ch} चैनल है।")),
        _step(f"fader:{ch}", "arrow", _say("Drag this fader down a little.", "Is fader ko thoda neeche kheencho.", "इस fader को थोड़ा नीचे खींचो।")),
    ]


def _export(ch):
    return "instructing", [
        _step("button:Export", "cursor_click", _say(
            "Click the Export button at the top right.",
            "Upar right mein Export button pe click karo.",
            "ऊपर दाईं ओर Export बटन पर क्लिक करो।")),
        _step("status", "check", _say(
            "When it is done, the status bar at the bottom says Saved.",
            "Ho jaane pe neeche status bar mein Saved dikhega.",
            "हो जाने पर नीचे status bar में Saved दिखेगा।")),
    ]


def _mute(ch):
    return "guiding", [
        _step(f"mute:{ch}", "circle", _say(
            f"This M button mutes the {ch} channel.",
            f"Yeh {ch} ka M button hai, isse dabao to {ch} mute ho jayega.",
            f"यह {ch} का M बटन है, इसे दबाओ तो {ch} mute हो जाएगा।")),
    ]


def _solo(ch):
    return "guiding", [
        _step(f"solo:{ch}", "point", _say(
            f"Press S here to hear only the {ch} channel.",
            f"Sirf {ch} sunna hai to yahan S dabao.",
            f"सिर्फ़ {ch} सुनना है तो यहाँ S दबाओ।")),
    ]


def _fader(ch):
    return "teaching", [
        _step(f"fader:{ch}", "highlight", _say(
            "This is a fader. It sets how loud one channel is.",
            "Yeh fader hai. Yeh ek channel ki awaaz control karta hai.",
            "यह fader है। यह एक चैनल की आवाज़ नियंत्रित करता है।"),
            write={"kind": "note", "lines": ["Fader = channel volume"]}),
        _step(f"knob:{ch}", "callout", _say(
            "Slide it up for louder, down for softer.",
            "Upar le jao to awaaz tez, neeche le jao to dheemi.",
            "ऊपर ले जाओ तो आवाज़ तेज़, नीचे ले जाओ तो धीमी।"), label="Volume"),
    ]


def _pan(ch):
    return "teaching", [
        _step(f"pan:{ch}", "circle", _say(
            f"This knob is the pan for {ch}.",
            f"Yeh {ch} ka pan knob hai.",
            f"यह {ch} का pan knob है।")),
        _step(f"pan:{ch}", "write", _say(
            "Turn it left or right to move the sound between your speakers.",
            "Ise left ya right ghumao to awaaz ek speaker se doosre ki taraf jaati hai.",
            "इसे left या right घुमाओ तो आवाज़ एक speaker से दूसरे की ओर जाती है।"),
            write={"kind": "note", "lines": ["Pan = left <-> right", "Centre = both speakers"]}),
    ]


def _tempo(ch):
    return "informative", [
        _step("tempo", "underline", _say(
            f"The tempo is {TEMPO} BPM.",
            f"Tempo abhi {TEMPO} BPM hai.",
            f"टेम्पो अभी {TEMPO} BPM है।")),
    ]


def _tracks(ch):
    names = ", ".join(CHANNELS[:-1])
    return "informative", [
        _step("strips", "rectangle", _say(
            f"There are {len(CHANNELS)} channels: {names} and {CHANNELS[-1]}.",
            f"Is mixer mein {len(CHANNELS)} channels hain: {names} aur {CHANNELS[-1]}.",
            f"इस mixer में {len(CHANNELS)} चैनल हैं: {names} और {CHANNELS[-1]}।")),
        _step("master", "spotlight", _say(
            "And this is the Master, where they all mix together.",
            "Aur yeh Master hai, jahan sab mil ke jaate hain.",
            "और यह Master है, जहाँ सब मिलकर जाते हैं।")),
    ]


def _levels(ch):
    return "informative", [
        _step("knob:Bass", "cross", _say(
            "The Bass meter is orange: it is too loud, at plus 3.2.",
            "Bass ka meter orange hai, matlab woh bahut loud hai, plus 3.2 pe.",
            "Bass का meter नारंगी है, यानी वह बहुत तेज़ है, plus 3.2 पर।")),
        _step("knob:Vocals", "check", _say(
            "Vocals is green, so that level is fine.",
            "Vocals green hai, toh woh level theek hai.",
            "Vocals हरा है, तो वह level ठीक है।")),
    ]


def _record(ch):
    return "instructing", [
        _step("button:Record", "cursor_click", _say(
            "Click Record to start recording.",
            "Recording shuru karne ke liye Record pe click karo.",
            "रिकॉर्डिंग शुरू करने के लिए Record पर क्लिक करो।")),
        _step("button:Stop", "point", _say(
            "Click Stop when you are done.",
            "Ho jaye to Stop dabao.",
            "हो जाए तो Stop दबाओ।")),
    ]


def _play(ch):
    return "guiding", [
        _step("button:Play", "cursor_click", _say(
            "Press Play to listen to the mix.",
            "Mix sunne ke liye Play dabao.",
            "मिक्स सुनने के लिए Play दबाओ।")),
    ]


def _effects(ch):
    return "guiding", [
        _step("effects", "spotlight", _say(
            "The effects are on the right.",
            "Effects yahan right side pe hain.",
            "Effects यहाँ दाईं ओर हैं।")),
        _step("effect:Reverb", "circle", _say(
            "Reverb is this one.",
            "Reverb yeh wala hai.",
            "Reverb यह वाला है।")),
    ]


def _overview(ch):
    return "guiding", [
        _step("mixer", "highlight", _say(
            "This is the mixer. Each strip is the channel of one instrument.",
            "Yeh mixer hai. Har strip ek instrument ka channel hai.",
            "यह mixer है। हर strip एक instrument का चैनल है।")),
        _step("master", "callout", _say(
            "All channels end up in the Master.",
            "Saare channels Master mein milte hain.",
            "सारे चैनल Master में मिलते हैं।"), label="Master"),
    ]


# (builder, words that must appear (any), words that make it more likely)
INTENTS = [
    (_levels, {"clip", "clipping", "orange", "red", "distort", "distortion", "meter", "meters", "levels", "balanced"}, {"loud", "theek", "fine", "ok"}),
    (_export, {"export", "save", "render", "bounce", "download"}, {"how", "kaise", "file"}),
    (_mute, {"mute", "silence", "chup", "unmute"}, {"band", "off"}),
    (_solo, {"solo", "akela", "alone", "sirf", "only"}, {"sunna", "hear"}),
    (_pan, {"pan", "panning", "stereo", "left", "right"}, {"what", "kya", "explain"}),
    (_tempo, {"tempo", "bpm", "speed"}, {"what", "kya", "kitna"}),
    (_tracks, {"many", "kitne", "kitna", "count", "tracks", "channels", "instruments"}, {"how", "kaun"}),
    (_record, {"record", "recording", "rec"}, {"how", "kaise", "start"}),
    (_play, {"play", "listen", "sunao", "bajao", "chalao", "suno"}, set()),
    (_effects, {"effect", "effects", "reverb", "delay", "compressor", "echo"}, {"where", "kahan"}),
    (_fader, {"fader", "slider", "faders"}, {"what", "kya", "explain", "samjhao", "matlab"}),
    (_bass_soft, {"soft", "quiet", "quieter", "lower", "down", "reduce", "kam", "dheema", "dheere", "neeche", "volume", "loud", "softer"}, {"how", "kaise", "karu", "bass"}),
]

_WORD = re.compile(r"\w+", re.UNICODE)

# Devanagari spellings of the keywords above, so Hindi questions match too.
_HINDI_ALIASES = {
    "बास": "bass", "बेस": "bass", "कम": "kam", "धीमा": "dheema", "धीरे": "dheere", "नीचे": "neeche",
    "आवाज़": "volume", "आवाज": "volume", "एक्सपोर्ट": "export", "सेव": "save", "म्यूट": "mute",
    "सोलो": "solo", "रिकॉर्ड": "record", "रिकॉर्डिंग": "recording", "टेम्पो": "tempo", "फ़ेडर": "fader",
    "फेडर": "fader", "पैन": "pan", "कितने": "kitne", "चैनल": "channels", "वोकल्स": "vocals",
    "रिवर्ब": "reverb", "इफ़ेक्ट": "effects", "इफेक्ट": "effects", "प्ले": "play", "चलाओ": "chalao",
    "सुनाओ": "sunao", "कैसे": "kaise", "क्या": "kya",
}


def _channel(words) -> str:
    for name in CHANNELS:
        if name.lower() in words or (name == "HiHat" and {"hi", "hat"} <= words):
            return name
    if "vocal" in words or "voice" in words:
        return "Vocals"
    return "Bass"


def sample_answer(question: str):
    """``(category, steps)`` for a question about the sample screen; every step has a ``box``."""
    words = {_HINDI_ALIASES.get(w, w) for w in _WORD.findall((question or "").lower())}
    channel = _channel(words)

    best, best_score = _overview, 0
    for builder, required, boosts in INTENTS:
        hits = len(words & required)
        if not hits:
            continue
        score = hits * 2 + len(words & boosts)
        if score > best_score:
            best, best_score = builder, score

    category, steps = best(channel)
    for step in steps:
        step["box"] = list(ELEMENTS[step["element"]])
    return category, steps
