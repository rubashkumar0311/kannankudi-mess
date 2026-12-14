"""
Tamil / Tanglish text normalizer for Ruby AI voice
==================================================

Problem: raw AI reply-ah direct-a TTS-ku anuppina,
  - "AI", "Rs.", "10,000", "P&L" madhiri short forms letter-by-letter-a padikkum
  - Latin Tanglish ("innaiku nalla irukku") English phonetics-la padikkum -> robot maadhiri
  - URL / file path / emoji ellam kolaru aakkum
  - Long sentence (70+ chars) oru chunk-a poidum -> model naduvula niruthidum

Solution: TTS-ku munnadi text-ah normalize pannu
  1. Markdown / emoji / URL / file path remove
  2. Short form -> full spoken form (AI -> ஏஐ, Rs -> ரூபாய், % -> சதவீதம்)
  3. Numbers -> spoken Tamil (10,000 -> பத்தாயிரம்) - digit-by-digit illa
  4. Common Tanglish words -> Tamil script (vanakkam -> வணக்கம்) so the
     multilingual model natural-a, South Indian slang-la pesum
  5. Chunk split word boundary-la mattum (mid-word cut illa)

Env: RUBY_TTS_SCRIPT = auto (default) | latin | tamil
     auto  = Tanglish words-ah Tamil script-ku maathi, English appadiye vidu
     tamil = ellame Tamil script
     latin = onnum maathaadhu (old behaviour)
"""

from __future__ import annotations

import os
import re

TAMIL_RANGE = re.compile(r"[\u0B80-\u0BFF]")

SCRIPT_MODE = os.getenv("RUBY_TTS_SCRIPT", "auto").strip().lower()

# ---------------------------------------------------------------------------
# 1. Short forms -> how a Tamil speaker actually says it
# ---------------------------------------------------------------------------
ABBREVIATIONS = {
    "ai": "ஏஐ",
    "ok": "ஓகே",
    "okay": "ஓகே",
    "p&l": "லாபம் நஷ்டம்",
    "pnl": "லாபம் நஷ்டம்",
    "rs": "ரூபாய்",
    "rs.": "ரூபாய்",
    "inr": "ரூபாய்",
    "usd": "டாலர்",
    "vix": "விஐஎக்ஸ்",
    "nse": "என்எஸ்இ",
    "bse": "பிஎஸ்இ",
    "ema": "ஈஎம்ஏ",
    "rsi": "ஆர்எஸ்ஐ",
    "atr": "ஏடிஆர்",
    "t1": "டார்கெட் ஒன்",
    "t2": "டார்கெட் டூ",
    "t3": "டார்கெட் த்ரீ",
    "sl": "ஸ்டாப் லாஸ்",
    "tp": "டார்கெட்",
    "qty": "குவாண்டிட்டி",
}

CURRENCY = {
    "\u20b9": " ரூபாய் ",
    "$": " டாலர் ",
    "\u20ac": " யூரோ ",
    "%": " சதவீதம் ",
    "&": " அண்ட் ",
    "+": " ப்ளஸ் ",
    "=": " ஈக்வல் ",
}

# ---------------------------------------------------------------------------
# 2. Common Tanglish -> Tamil script (spoken form, not bookish)
# ---------------------------------------------------------------------------
TANGLISH = {
    # greetings / fillers
    "vanakkam": "வணக்கம்", "vanakam": "வணக்கம்", "hello": "ஹலோ",
    "hi": "ஹாய்", "bro": "ப்ரோ", "da": "டா", "di": "டி",
    "machan": "மச்சான்", "anna": "அண்ணா", "thala": "தல",
    "sari": "சரி", "seri": "சரி", "ok": "ஓகே", "okay": "ஓகே",
    "aama": "ஆமா", "aamaa": "ஆமா", "illa": "இல்ல", "illai": "இல்லை",
    "vendaam": "வேண்டாம்", "venum": "வேணும்", "venumaa": "வேணுமா",
    "podhum": "போதும்", "romba": "ரொம்ப", "konjam": "கொஞ்சம்",
    "nalla": "நல்லா", "nalladhu": "நல்லது", "mosam": "மோசம்",
    "super": "சூப்பர்", "semma": "செம்ம", "vera": "வேற",
    "innum": "இன்னும்", "ippo": "இப்போ", "ippove": "இப்போவே",
    "appo": "அப்போ", "apo": "அப்போ", "pinna": "பின்ன",
    "enna": "என்ன", "epdi": "எப்படி", "eppadi": "எப்படி",
    "ippadi": "இப்படி", "appadi": "அப்படி", "epdiyum": "எப்படியும்",
    "yaaru": "யாரு", "yenna": "என்ன", "edhu": "எது", "edhukku": "எதுக்கு",
    "eppo": "எப்போ", "enge": "எங்கே", "enga": "எங்க",
    # pronouns / grammar glue
    "naan": "நான்", "nan": "நான்", "en": "என்", "ennoda": "என்னோட",
    "nee": "நீ", "neenga": "நீங்க", "ungal": "உங்க", "ungaloda": "உங்களோட",
    "avan": "அவன்", "aval": "அவள்", "avanga": "அவங்க", "adhu": "அது",
    "idhu": "இது", "indha": "இந்த", "andha": "அந்த",
    "ellam": "எல்லாம்", "ellaam": "எல்லாம்", "onnu": "ஒன்னு",
    "rendu": "ரெண்டு", "moonu": "மூணு",
    # verbs
    "irukku": "இருக்கு", "irukka": "இருக்கா", "irukkum": "இருக்கும்",
    "irundhadhu": "இருந்தது", "irundha": "இருந்தா",
    "pannu": "பண்ணு", "pannunga": "பண்ணுங்க", "panniten": "பண்ணிட்டேன்",
    "pannitten": "பண்ணிட்டேன்", "pannikalam": "பண்ணிக்கலாம்",
    "panren": "பண்றேன்", "panrom": "பண்றோம்", "pannum": "பண்ணும்",
    "sollu": "சொல்லு", "sollunga": "சொல்லுங்க", "solludhu": "சொல்லுது",
    "solluthu": "சொல்லுது", "sonnen": "சொன்னேன்", "sollren": "சொல்றேன்",
    "kelu": "கேளு", "kelunga": "கேளுங்க", "kekkudhu": "கேக்குது",
    "paaru": "பாரு", "paarunga": "பாருங்க", "paakuren": "பாக்குறேன்",
    "po": "போ", "ponga": "போங்க", "poitu": "போயிட்டு",
    "poiduchu": "போயிடுச்சு", "aachu": "ஆச்சு", "aayiduchu": "ஆயிடுச்சு",
    "vandhudhu": "வந்துட்டு", "vandhuchu": "வந்துச்சு", "varum": "வரும்",
    "eduthu": "எடுத்து", "eduthukalam": "எடுத்துக்கலாம்",
    "podalam": "போடலாம்", "podu": "போடு", "pottu": "போட்டு",
    "vaangunga": "வாங்குங்க", "vaanga": "வாங்க",
    "mudiyum": "முடியும்", "mudiyadhu": "முடியாது", "mudinjachu": "முடிஞ்சாசு",
    "theriyum": "தெரியும்", "theriyala": "தெரியல", "theriyudhu": "தெரியுது",
    "puriyum": "புரியும்", "puriyala": "புரியல", "puriyudhu": "புரியுது",
    "venum": "வேணும்", "vendum": "வேண்டும்",
    # time / market
    "innaiku": "இன்னைக்கு", "innaikku": "இன்னைக்கு", "inniku": "இன்னைக்கு",
    "naalai": "நாளை", "naaliku": "நாளைக்கு", "nethu": "நேத்து",
    "kaalai": "காலை", "saayangaalam": "சாயங்காலம்", "nightu": "நைட்",
    "vaaram": "வாரம்", "maasam": "மாசம்", "varusham": "வருஷம்",
    "market": "மார்க்கெட்", "trading": "டிரேடிங்", "trade": "டிரேட்",
    "stock": "ஸ்டாக்", "stocks": "ஸ்டாக்ஸ்", "share": "ஷேர்",
    "profit": "ப்ராஃபிட்", "loss": "லாஸ்", "price": "ப்ரைஸ்",
    "buy": "பை", "sell": "செல்", "entry": "என்ட்ரி", "exit": "எக்ஸிட்",
    "target": "டார்கெட்", "stop": "ஸ்டாப்", "stop-loss": "ஸ்டாப் லாஸ்",
    "position": "பொசிஷன்", "capital": "கேபிட்டல்", "risk": "ரிஸ்க்",
    "signal": "சிக்னல்", "alert": "அலர்ட்", "order": "ஆர்டர்",
    "broker": "ப்ரோக்கர்", "zerodha": "ஜெரோதா", "paper": "பேப்பர்",
    "open": "ஓபன்", "close": "க்ளோஸ்", "high": "ஹை", "low": "லோ",
    "volume": "வால்யூம்", "chart": "சார்ட்", "trend": "ட்ரெண்ட்",
    "breakout": "பிரேக்அவுட்", "dip": "டிப்", "swing": "ஸ்விங்",
    "intraday": "இன்ட்ராடே", "delivery": "டெலிவரி",
    "rupees": "ரூபாய்", "rupee": "ரூபாய்", "lakh": "லட்சம்",
    "crore": "கோடி", "thousand": "ஆயிரம்",
    # assistant / system
    "ruby": "ரூபி", "assistant": "அசிஸ்டன்ட்", "status": "ஸ்டேட்டஸ்",
    "file": "ஃபைல்", "folder": "ஃபோல்டர்", "screen": "ஸ்க்ரீன்",
    "screenshot": "ஸ்க்ரீன்ஷாட்", "message": "மெசேஜ்", "voice": "வாய்ஸ்",
    "tamil": "தமிழ்", "tanglish": "டங்லிஷ்", "english": "இங்கிலிஷ்",
    "computer": "கம்ப்யூட்டர்", "laptop": "லேப்டாப்", "phone": "ஃபோன்",
    "internet": "இன்டர்நெட்", "model": "மாடல்", "memory": "மெமரி",
    "error": "எரர்", "problem": "பிரச்சனை", "help": "ஹெல்ப்",
    "thanks": "தேங்க்ஸ்", "thank": "தேங்க்", "sorry": "சாரி",
    "please": "ப்ளீஸ்", "ready": "ரெடி", "perfect": "பெர்ஃபெக்ட்",
    "correct": "கரெக்ட்", "wrong": "ராங்", "safe": "சேஃப்",
    "today": "இன்னைக்கு", "tomorrow": "நாளைக்கு", "yesterday": "நேத்து",
    "morning": "மார்னிங்", "evening": "ஈவ்னிங்", "week": "வீக்",
    # common verbs / fillers the AI uses a lot
    "la": "ல", "ku": "க்கு", "panna": "பண்ண", "porom": "போறோம்",
    "poren": "போறேன்", "pesalam": "பேசலாம்", "pesunga": "பேசுங்க",
    "paakalam": "பாக்கலாம்", "paakuren": "பாக்குறேன்", "vachikalam": "வச்சிக்கலாம்",
    "delete": "டெலீட்", "wait": "வெயிட்", "rate": "ரேட்", "win": "வின்",
    "check": "செக்", "send": "செண்ட்", "start": "ஸ்டார்ட்",
    "server": "சர்வர்", "bot": "பாட்", "plan": "பிளான்", "update": "அப்டேட்",
    "strategy": "ஸ்ட்ராடஜி", "work": "வொர்க்", "slow": "ஸ்லோ", "fast": "ஃபாஸ்ட்",
    "good": "குட்", "bad": "பேட்", "very": "வெரி", "big": "பிக்", "small": "ஸ்மால்",
    "level": "லெவல்", "ready": "ரெடி", "done": "டன்", "again": "அகைன்",
    "morning-ku": "மார்னிங்", "time": "டைம்", "day": "டே", "date": "டேட்",
}

# ---------------------------------------------------------------------------
# 3. Numbers -> spoken Tamil (digit-by-digit padikkama)
# ---------------------------------------------------------------------------
_ONES = {
    0: "பூஜ்யம்", 1: "ஒன்னு", 2: "ரெண்டு", 3: "மூணு", 4: "நாலு",
    5: "ஐந்து", 6: "ஆறு", 7: "ஏழு", 8: "எட்டு", 9: "ஒன்பது",
    10: "பத்து", 11: "பதினொன்னு", 12: "பன்னெண்டு", 13: "பதிமூணு",
    14: "பதினாலு", 15: "பதினஞ்சு", 16: "பதினாறு", 17: "பதினேழு",
    18: "பதினெட்டு", 19: "பத்தொன்பது",
}
_TENS = {
    20: "இருபது", 30: "முப்பது", 40: "நாற்பது", 50: "ஐம்பது",
    60: "அறுபது", 70: "எழுபது", 80: "எண்பது", 90: "தொண்ணூறு",
}
_HUNDREDS = {
    1: "நூறு", 2: "இருநூறு", 3: "முந்நூறு", 4: "நானூறு",
    5: "ஐந்நூறு", 6: "அறுநூறு", 7: "எழுநூறு", 8: "எண்ணூறு",
    9: "தொள்ளாயிரம்",
}
_THOUSANDS = {
    1: "ஆயிரம்", 2: "ரெண்டாயிரம்", 3: "மூவாயிரம்", 4: "நாலாயிரம்",
    5: "ஐந்தாயிரம்", 6: "ஆறாயிரம்", 7: "ஏழாயிரம்", 8: "எண்ணாயிரம்",
    9: "ஒன்பதாயிரம்", 10: "பத்தாயிரம்",
}


def tamil_number(n: int) -> str:
    """0 - 99,99,999 varai spoken Tamil-la ezhuthu."""
    n = int(n)
    if n < 0:
        return "மைனஸ் " + tamil_number(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens, rem = divmod(n, 10)
        out = _TENS[tens * 10]
        return out if rem == 0 else f"{out} {_ONES[rem]}"
    if n < 1000:
        h, rem = divmod(n, 100)
        out = _HUNDREDS[h]
        return out if rem == 0 else f"{out} {tamil_number(rem)}"
    if n < 100000:
        th, rem = divmod(n, 1000)
        out = _THOUSANDS.get(th) or f"{tamil_number(th)} ஆயிரம்"
        return out if rem == 0 else f"{out} {tamil_number(rem)}"
    lakh, rem = divmod(n, 100000)
    out = f"{tamil_number(lakh)} லட்சம்"
    return out if rem == 0 else f"{out} {tamil_number(rem)}"


# ---------------------------------------------------------------------------
# 4. Helpers
# ---------------------------------------------------------------------------
def has_tamil(text: str) -> bool:
    return bool(TAMIL_RANGE.search(text or ""))


def _strip_markdown(text: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)          # images
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)        # [text](url)
    text = re.sub(r"https?://\S+", " லிங்க் ", text)             # urls
    text = re.sub(r"www\.\S+", " லிங்க் ", text)
    text = re.sub(r"[A-Za-z]:\\[^\s]+", " ஃபைல் ", text)         # windows path
    text = re.sub(r"[\w./-]+\.(py|txt|csv|json|md|xlsx?|bat|log)\b", " ஃபைல் ", text)
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"[*_#>]+", " ", text)
    return text


def _map_tokens(text: str, mapping: dict) -> str:
    """Whitespace token boundary-la mattum replace pannu (word mudiyala)."""
    def repl(match: re.Match) -> str:
        return mapping[match.group(0).lower()]
    if not mapping:
        return text
    pattern = r"(?<![A-Za-z])(" + "|".join(
        re.escape(k) for k in sorted(mapping, key=len, reverse=True)
    ) + r")(?![A-Za-z])"
    return re.sub(pattern, repl, text, flags=re.I)


def _numbers(text: str) -> str:
    def decimal(match: re.Match) -> str:
        whole = int(match.group(1).replace(",", ""))
        digits = " ".join(_ONES[int(d)] for d in match.group(2))
        return f"{tamil_number(whole)} புள்ளி {digits}"

    text = re.sub(r"(\d[\d,]*)[.](\d+)", decimal, text)

    def repl(match: re.Match) -> str:
        raw = match.group(0).replace(",", "")
        try:
            return tamil_number(int(raw))
        except ValueError:
            return match.group(0)
    return re.sub(r"\d[\d,]*", repl, text)


def _transliterate(text: str) -> str:
    """Tanglish words-ah Tamil script-ku maathu. English words appadiye irukkum."""
    if SCRIPT_MODE == "latin":
        return text

    out = []
    for token in text.split():
        core = re.sub(r"[^\w'-]", "", token)
        key = core.lower().strip("-'")
        if key and key in TANGLISH:
            tamil = TANGLISH[key]
            prefix = token[: token.find(core)] if core and core in token else ""
            suffix = token[token.find(core) + len(core):] if core and core in token else ""
            out.append(f"{prefix}{tamil}{suffix}")
        else:
            out.append(token)
    return " ".join(out)


def _punctuation(text: str) -> str:
    for src, dst in (
        ("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"'),
        ("\u2013", "-"), ("\u2014", "-"), ("\u2026", "."),
    ):
        text = text.replace(src, dst)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2190-\u27BF\u2B00-\u2BFF]", " ", text)
    text = text.replace("!", ".")
    text = re.sub(r"[?]{2,}", "?", text)
    text = re.sub(r"[.]{2,}", ".", text)
    text = re.sub(r"[,]{2,}", ",", text)
    text = re.sub(r"[;:]{2,}", " ", text)
    text = re.sub(r"\.(?=[A-Za-z])", ". ", text)   # "ok.Now" -> "ok. Now"
    text = re.sub(r"\s+", " ", text).strip()
    if text and text[-1] not in ".?,":
        text += "."
    return text


# ---------------------------------------------------------------------------
# 5. Public API
# ---------------------------------------------------------------------------
def normalize_for_speech(text: str) -> str:
    """TTS-ku munnadi text-ah natural-a maathu."""
    if not text:
        return ""
    text = _strip_markdown(str(text))
    text = _punctuation(text)
    text = _map_tokens(text, ABBREVIATIONS)
    text = _map_tokens(text, CURRENCY)
    text = _numbers(text)
    text = _transliterate(text)
    text = re.sub(r"\s+([.,?!])", r"\1", text)   # "சதவீதம் ." -> "சதவீதம்."
    text = re.sub(r"\s+", " ", text).strip()
    return text


def tts_chunks(text: str, max_chars: int = 65) -> list[str]:
    """Sentence/chunk split - **word boundary-la mattum** (mid-word cut illa).

    Pocket TTS oru chunk-ku ~50 token dhaan, adhanaala 65 char mela
    irundha mela word boundary-la vetti viduvom. Word-a naduvula
    vettina 'letter-by-letter' madhiri broken sound varum.
    """
    if not text:
        return []

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    chunks: list[str] = []

    for sentence in sentences:
        if len(sentence) <= max_chars:
            chunks.append(sentence)
            continue

        # Comma-vaela natru, appuram word boundary
        parts = [p.strip() for p in re.split(r"(?<=[,])\s+", sentence) if p.strip()]
        current = ""
        for part in parts:
            while len(part) > max_chars:
                cut = part.rfind(" ", 0, max_chars)
                cut = cut if cut > 0 else max_chars
                head, part = part[:cut].strip(), part[cut:].strip()
                if current:
                    chunks.append(current)
                    current = ""
                if head:
                    chunks.append(head)
            if not part:
                continue
            if not current:
                current = part
            elif len(current) + 1 + len(part) <= max_chars:
                current = f"{current} {part}"
            else:
                chunks.append(current)
                current = part
        if current:
            chunks.append(current)

    return [c for c in chunks if c]


if __name__ == "__main__":
    samples = [
        "Vanakkam Rubash! Naan Ruby AI. Innaiku trading nalla irukku bro.",
        "Strategy B la 10,000 rupees profit. P&L +1,289.66, win rate 60%.",
        "Indha file delete panna porom: C:\\Users\\Rubash\\data.csv (2.3 KB). OK?",
        "சொல்லுது பாருங்க, இன்னைக்கு market நல்லா இருக்கு.",
    ]
    for s in samples:
        print("-" * 70)
        print("IN :", s)
        print("OUT:", normalize_for_speech(s))
        print("CHUNKS:", tts_chunks(normalize_for_speech(s)))
