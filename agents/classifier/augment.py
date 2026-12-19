"""Synthetic training snippets: betting spam and clean official notices in English, Hindi and Telugu.

    python -m agents.classifier.augment --out data/classifier/synthetic_train.jsonl

Every row has "source": "synthetic" and a "group" (the vocabulary slot it was built from). Synthetic rows
are for TRAINING ONLY. They are never used as test data, and `evaluate.py` refuses to report them as the
real result. Hard negatives are included: honest pages that use "lottery", "result", "game" or "bet" in
other senses, so the model does not learn "word X means spam".

The phrases are written by hand from everyday usage. They are not machine translations and have not been
checked by a native speaker. See docs/DATA_CARD.md.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

from agents.classifier.features import detect_script

# Betting and gambling vocabulary, per language: (slot name, phrase).
GAMES: dict[str, list[tuple[str, str]]] = {
    "en": [
        ("satta", "satta matka"),
        ("teenpatti", "teen patti"),
        ("rummy", "rummy"),
        ("aviator", "aviator game"),
        ("casino", "online casino"),
        ("slots", "jackpot slots"),
        ("roulette", "live roulette"),
        ("cricketbet", "cricket betting"),
        ("betapp", "betting app"),
        ("lotto", "lottery tips"),
    ],
    "hi": [
        ("satta", "सट्टा मटका"),
        ("teenpatti", "तीन पत्ती"),
        ("rummy", "रमी"),
        ("aviator", "एविएटर गेम"),
        ("casino", "ऑनलाइन कैसीनो"),
        ("slots", "जैकपॉट स्लॉट"),
        ("roulette", "लाइव रूलेट"),
        ("cricketbet", "क्रिकेट सट्टा"),
        ("betapp", "बेटिंग ऐप"),
        ("lotto", "लॉटरी टिप्स"),
    ],
    "te": [
        ("satta", "మట్కా"),
        ("teenpatti", "తీన్ పత్తి"),
        ("rummy", "రమ్మీ యాప్"),
        ("aviator", "ఏవియేటర్ గేమ్"),
        ("casino", "ఆన్‌లైన్ క్యాసినో"),
        ("slots", "జాక్‌పాట్ స్లాట్"),
        ("roulette", "లైవ్ రౌలెట్"),
        ("cricketbet", "క్రికెట్ బెట్టింగ్"),
        ("betapp", "బెట్టింగ్ యాప్"),
        ("lotto", "లాటరీ టిప్స్"),
    ],
}

OFFERS: dict[str, list[str]] = {
    "en": [
        "bonus on your first deposit",
        "withdraw instantly via UPI",
        "win real money every day",
        "free spins with no deposit",
        "weekly cashback for all players",
        "guaranteed winners, pay after you win",
    ],
    "hi": [
        "पहले डिपॉज़िट पर बोनस पाएं",
        "UPI से तुरंत निकासी",
        "रोज़ असली पैसे जीतें",
        "बिना डिपॉज़िट के मुफ्त स्पिन",
        "हर हफ्ते कैशबैक",
        "जीतने पर ही पैसे दें, पक्के विजेता",
    ],
    "te": [
        "మొదటి డిపాజిట్‌పై బోనస్ పొందండి",
        "UPI ద్వారా వెంటనే విత్‌డ్రా",
        "ప్రతిరోజూ నిజమైన డబ్బు గెలవండి",
        "డిపాజిట్ లేకుండా ఉచిత స్పిన్స్",
        "ప్రతి వారం క్యాష్‌బ్యాక్",
        "గెలిస్తేనే డబ్బు చెల్లించండి",
    ],
}

CALLS: dict[str, list[str]] = {
    "en": [
        "Download the app now.",
        "Register today.",
        "Join the club now.",
        "Play now and claim your bonus.",
    ],
    "hi": ["अभी ऐप डाउनलोड करें।", "आज ही रजिस्टर करें।", "अभी जुड़ें।", "अभी खेलें और बोनस लें।"],
    "te": ["ఇప్పుడే యాప్ డౌన్‌లోడ్ చేయండి.", "ఈరోజే రిజిస్టర్ అవ్వండి.", "ఇప్పుడే చేరండి.", "ఇప్పుడే ఆడి బోనస్ పొందండి."],
}

SPAM_HOOKS: dict[str, list[str]] = {
    "en": ["Big win today!", "Play and win big!", "Best site for", "Top rated", "Live now:"],
    "hi": ["आज की बड़ी जीत!", "खेलें और बड़ा जीतें!", "सबसे भरोसेमंद साइट:", "टॉप रेटेड:", "अभी लाइव:"],
    "te": ["ఈరోజు పెద్ద గెలుపు!", "ఆడండి, పెద్దగా గెలవండి!", "అత్యుత్తమ సైట్:", "టాప్ రేటెడ్:", "ఇప్పుడే లైవ్:"],
}

# Official notices: (slot, event phrase) per language. Dates and years are plain digits.
EVENTS: dict[str, list[tuple[str, str]]] = {
    "en": [
        ("admission", "admission form submission"),
        ("scholarship", "scholarship application"),
        ("results", "examination results"),
        ("tender", "tender notice"),
        ("fees", "fee payment"),
        ("library", "library membership renewal"),
    ],
    "hi": [
        ("admission", "प्रवेश फॉर्म जमा करना"),
        ("scholarship", "छात्रवृत्ति आवेदन"),
        ("results", "परीक्षा परिणाम"),
        ("tender", "निविदा सूचना"),
        ("fees", "शुल्क जमा करना"),
        ("library", "पुस्तकालय सदस्यता नवीनीकरण"),
    ],
    "te": [
        ("admission", "ప్రవేశ దరఖాస్తు సమర్పణ"),
        ("scholarship", "ఉపకార వేతన దరఖాస్తు"),
        ("results", "పరీక్ష ఫలితాలు"),
        ("tender", "టెండర్ నోటీసు"),
        ("fees", "ఫీజు చెల్లింపు"),
        ("library", "గ్రంథాలయ సభ్యత్వ పునరుద్ధరణ"),
    ],
}

CLEAN_FRAMES: dict[str, list[str]] = {
    "en": [
        "Notice: the {event} for the {year} session closes on {date} at the college office.",
        "Circular: {event} for {year} will be published on {date} on the official website.",
        "Office order: {event} schedule for {year} is revised. Details are available at the department.",
    ],
    "hi": [
        "सूचना: {year} सत्र के लिए {event} की अंतिम तिथि {date} है। विवरण महाविद्यालय कार्यालय में देखें।",
        "परिपत्र: {year} के लिए {event} की सूची {date} को विभागीय वेबसाइट पर प्रकाशित होगी।",
        "कार्यालय आदेश: {year} के {event} का कार्यक्रम संशोधित किया गया है।",
    ],
    "te": [
        "ప్రకటన: {year} సెషన్ కోసం {event} గడువు {date}. వివరాలు కళాశాల కార్యాలయంలో చూడండి.",
        "సర్క్యులర్: {year} {event} జాబితా {date} న అధికారిక వెబ్‌సైట్‌లో ప్రచురించబడుతుంది.",
        "కార్యాలయ ఉత్తర్వు: {year} {event} షెడ్యూల్ సవరించబడింది.",
    ],
}

# Hard negatives: legitimate text that shares a surface word with the spam vocabulary.
HARD_NEGATIVES: dict[str, list[str]] = {
    "en": [
        "The State Lottery Department has published the draw schedule for {year}. Results will be uploaded to the official portal.",
        "Inter-college sports day: registration for cricket and chess closes on {date}. Bring your student ID.",
        "Beta testing of the student portal starts on {date}. Staff will email the login guide.",
        "Results of the district chess game tournament will be displayed on the notice board on {date}.",
        "Alphabetical list of selected candidates is displayed on the notice board. Check your roll number.",
        "The bet on the new hostel block was approved by the building committee in {year}.",
    ],
    "hi": [
        "राज्य लॉटरी विभाग ने {year} के ड्रा का कार्यक्रम जारी किया है। परिणाम आधिकारिक पोर्टल पर उपलब्ध होंगे।",
        "अंतर-महाविद्यालय खेल दिवस: क्रिकेट और शतरंज के पंजीकरण की अंतिम तिथि {date} है।",
        "छात्र पोर्टल का बीटा परीक्षण {date} से शुरू होगा। लॉगिन गाइड ईमेल से भेजी जाएगी।",
        "जिला शतरंज खेल प्रतियोगिता के परिणाम {date} को सूचना पट पर लगेंगे।",
        "चयनित अभ्यर्थियों की वर्णानुक्रम सूची सूचना पट पर लगाई गई है। अपना रोल नंबर जांचें।",
        "छात्रावास भवन के प्रस्ताव को {year} में भवन समिति ने मंजूरी दी।",
    ],
    "te": [
        "రాష్ట్ర లాటరీ శాఖ {year} డ్రా షెడ్యూల్‌ను ప్రకటించింది. ఫలితాలు అధికారిక పోర్టల్‌లో ఉంటాయి.",
        "అంతర్ కళాశాల క్రీడా దినోత్సవం: క్రికెట్, చెస్ నమోదు గడువు {date}. విద్యార్థి గుర్తింపు కార్డు తీసుకురండి.",
        "విద్యార్థి పోర్టల్ బీటా పరీక్ష {date} నుంచి ప్రారంభమవుతుంది. లాగిన్ మార్గదర్శిని ఇమెయిల్ ద్వారా పంపబడుతుంది.",
        "జిల్లా చెస్ ఆట పోటీ ఫలితాలు {date} న నోటీసు బోర్డులో ఉంటాయి.",
        "ఎంపికైన అభ్యర్థుల అక్షర క్రమ జాబితా నోటీసు బోర్డులో ఉంది. మీ రోల్ నంబర్ చూసుకోండి.",
        "హాస్టల్ భవనం ప్రతిపాదనను {year} లో భవన కమిటీ ఆమోదించింది.",
    ],
}

YEARS = ("2025", "2026", "2027")


def _date(rng: random.Random) -> str:
    return f"{rng.randint(1, 28):02d}-{rng.randint(1, 12):02d}-{rng.choice(YEARS)}"


def _spam_sentence(lang: str, rng: random.Random) -> tuple[str, str]:
    slot, game = rng.choice(GAMES[lang])
    offer = rng.choice(OFFERS[lang])
    call = rng.choice(CALLS[lang])
    hook = rng.choice(SPAM_HOOKS[lang])
    return slot, f"{hook} {game} - {offer}. {call}"


def _clean_sentence(lang: str, rng: random.Random) -> tuple[str, str]:
    slot, event = rng.choice(EVENTS[lang])
    frame = rng.choice(CLEAN_FRAMES[lang])
    text = frame.format(event=event, year=rng.choice(YEARS), date=_date(rng))
    return slot, text


def _hard_negative(lang: str, rng: random.Random) -> tuple[str, str]:
    text = rng.choice(HARD_NEGATIVES[lang]).format(year=rng.choice(YEARS), date=_date(rng))
    return "hard-negative", text


def generate(*, per_language: int = 150, hard_per_language: int = 40, seed: int = 7) -> list[dict[str, Any]]:
    """Deterministic synthetic rows. Duplicate texts are dropped."""
    rng = random.Random(seed)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(label: str, lang: str, group: str, text: str, *, hard: bool = False) -> None:
        if text in seen:
            return
        seen.add(text)
        row: dict[str, Any] = {
            "id": f"syn-{len(rows):05d}",
            "label": label,
            "lang": lang,
            "text": text,
            "group": group,
            "source": "synthetic",
        }
        if hard:
            row["hard_negative"] = True
        rows.append(row)

    for lang in ("en", "hi", "te"):
        for _ in range(per_language * 3):  # oversample, dedupe, then trim
            slot, text = _spam_sentence(lang, rng)
            add("spam", lang, f"spam-{lang}-{slot}", text)
        spam_count = sum(1 for r in rows if r["lang"] == lang and r["label"] == "spam")
        for _ in range(per_language * 3):
            slot, text = _clean_sentence(lang, rng)
            add("clean", lang, f"clean-{lang}-{slot}", text)
        for _ in range(hard_per_language * 3):
            slot, text = _hard_negative(lang, rng)
            add("clean", lang, f"clean-{lang}-hard", text, hard=True)
        if spam_count == 0:
            raise RuntimeError(f"no spam generated for {lang}")
    return _trim(rows, per_language, hard_per_language)


def _trim(rows: list[dict[str, Any]], per_language: int, hard_per_language: int) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    for lang in ("en", "hi", "te"):
        spam = [r for r in rows if r["lang"] == lang and r["label"] == "spam"][:per_language]
        clean = [
            r for r in rows if r["lang"] == lang and r["label"] == "clean" and not r.get("hard_negative")
        ]
        hard = [r for r in rows if r["lang"] == lang and r.get("hard_negative")][:hard_per_language]
        kept.extend(spam + clean[:per_language] + hard)
    for index, row in enumerate(kept):
        row["id"] = f"syn-{index:05d}"
    return kept


def script_agreement(rows: list[dict[str, Any]]) -> float:
    """Share of rows whose detected script (features.detect_script) matches the language they were built in.
    Romanised English-style rows always match. A low value means the templates mix scripts unexpectedly."""
    if not rows:
        return 0.0
    hits = sum(1 for r in rows if detect_script(r["text"]) == r["lang"])
    return hits / len(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agents.classifier.augment")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--per-language", type=int, default=150)
    parser.add_argument("--hard-per-language", type=int, default=40)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    rows = generate(per_language=args.per_language, hard_per_language=args.hard_per_language, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    spam = sum(1 for r in rows if r["label"] == "spam")
    print(f"wrote {len(rows)} synthetic rows ({spam} spam, {len(rows) - spam} clean) to {args.out}")
    print(f"script agreement (detect_script matches the template language): {script_agreement(rows):.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
