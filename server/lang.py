"""Language detection for mixed English / Hindi / Hinglish questions.

Whisper is never pinned to a language, so a Hinglish question may come back with
``language="hi"`` and Latin text, or ``"en"`` with Hindi words in it. The reply
language is therefore decided from the transcript itself:

* any Devanagari letter -> ``hindi`` (reply in Devanagari),
* Latin text with Hinglish words in it -> ``hinglish`` (reply in Latin letters),
* otherwise -> ``english``.
"""

from __future__ import annotations

import re

LANGUAGES = ("english", "hinglish", "hindi")

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_WORD = re.compile(r"[a-z']+")

# One of these is enough: they are not English words.
_STRONG = {
    "kaise", "kaisa", "kaisi", "karu", "karun", "karoon", "karo", "kya", "kyaa", "hai", "hain",
    "kahan", "kahaan", "kidhar", "kyun", "kyon", "mujhe", "batao", "bataiye", "samjhao",
    "dikhao", "kitne", "kitna", "kitni", "yeh", "kaun", "kaunsa", "konsa", "nahi", "nahin",
    "chahiye", "sakta", "sakte", "sakti", "karna", "karne", "wala", "wali", "hota", "hoti",
    "thoda", "zyada", "jyada", "kholo", "dabao", "chalao", "bajao", "matlab", "aur", "abhi",
    "mera", "meri", "mere", "apna", "apni", "raha", "rahi", "rahe", "dheere", "dheema", "neeche",
    "upar", "accha", "acha", "haan", "kab", "kar", "kardo", "kariye",
}
# These are also English words, so two are needed.
# ("to", "me", "par", "band" are left out: "show me how to" is English.)
_WEAK = {"ko", "ka", "ki", "ke", "mein", "pe", "ye", "woh", "wo", "toh", "se", "kam"}


def detect_language(text: str, whisper_language: str | None = None) -> str:
    text = text or ""
    if _DEVANAGARI.search(text):
        return "hindi"
    words = _WORD.findall(text.lower())
    strong = sum(word in _STRONG for word in words)
    weak = sum(word in _WEAK for word in words)
    if strong >= 1 or weak >= 2:
        return "hinglish"
    if whisper_language == "hi" and words:
        return "hinglish"
    return "english"


def speech_locale(language: str) -> str:
    """The browser voice to use for ``language``."""
    return "hi-IN" if language in ("hindi", "hinglish") else "en-IN"


# Fixed lines the server says itself, in every reply language.
PHRASES = {
    "repeat": {
        "english": "Sorry, I didn't catch that. Could you say it again, a little more clearly?",
        "hinglish": "Thoda clearly dobara bolo?",
        "hindi": "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। थोड़ा साफ़ दोबारा बोलिए?",
    },
    "fallback": {
        "english": "I can help with anything on your screen. Ask me where something is, how to do something, or what it means.",
        "hinglish": "Main screen ki kisi bhi cheez mein help kar sakta hoon. Poochho kuch kahan hai, kaise karna hai, ya iska matlab kya hai.",
        "hindi": "मैं स्क्रीन की किसी भी चीज़ में मदद कर सकता हूँ। पूछिए कुछ कहाँ है, कैसे करना है, या इसका मतलब क्या है।",
    },
    "match": {
        "english": "This is the '{text}' part.",
        "hinglish": "Yeh '{text}' wala hissa hai.",
        "hindi": "यह '{text}' वाला हिस्सा है।",
    },
    "match_more": {
        "english": "Add a Gemini key and I can explain this part properly.",
        "hinglish": "Poora jawab chahiye to Gemini key add karo, phir main ise achhe se samjhaunga.",
        "hindi": "पूरा जवाब चाहिए तो Gemini key जोड़िए, फिर मैं इसे अच्छे से समझाऊँगा।",
    },
    "no_match": {
        "english": "I couldn't find '{text}' on this screen. Try the sample screen, or add a Gemini key for full answers.",
        "hinglish": "Mujhe is screen pe '{text}' nahi mila. Sample screen try karo, ya poore jawab ke liye Gemini key add karo.",
        "hindi": "मुझे इस स्क्रीन पर '{text}' नहीं मिला। Sample screen आज़माइए, या पूरे जवाब के लिए Gemini key जोड़िए।",
    },
    "no_text": {
        "english": "I couldn't read any text on this screen. Try a clearer screenshot.",
        "hinglish": "Is screen pe mujhe koi text nahi dikha. Thoda saaf screenshot try karo.",
        "hindi": "इस स्क्रीन पर मुझे कोई text नहीं दिखा। थोड़ा साफ़ screenshot आज़माइए।",
    },
}


def phrase(key: str, language: str, **values) -> str:
    template = PHRASES[key].get(language) or PHRASES[key]["english"]
    return template.format(**values)


# Every Hinglish word the detector knows; the mock matcher ignores them.
HINGLISH_WORDS = frozenset(_STRONG | _WEAK)
