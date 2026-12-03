"""Deterministic retrieval-oriented text enrichment for datasheet chunks.

The functions here never rewrite the source text -- they only *append* a
bounded ``Search aliases:`` line with spellings and semantic expansions that
help lexical BM25 and embedding retrieval bridge the gap between OCR'd
LaTeX math (subscripts, spaced-out digits) and plain-text queries.

Both the indexing side (:func:`enrich_retrieval_text`) and the query side
(:func:`normalize_query`) share the same alias library so a symbol written one
way on either side matches the other.
"""

from __future__ import annotations

import re
import unicodedata

_SPACE = re.compile(r"\s+")
_SYMBOL = re.compile(
    r"\b(?:t(?:PLH|PHL|r|f|pd)|V(?:IH|IL|OH|OL|CC|DD)|I(?:IH|IL|OH|OL|CC|DD)|"
    r"R(?:PU|PD)|C(?:IN|OUT)|n?OE|SCL|SDA)\b",
    re.IGNORECASE,
)
_UNIT = re.compile(r"(?<![\wμ])(?:u|μ|µ)(?:s|a|v|f|h)\b", re.IGNORECASE)

# LaTeX inline/display math delimited by one or two dollar signs (may span lines).
_MATH = re.compile(r"\$\$(.*?)\$\$|\$(.*?)\$", re.DOTALL)
# A standalone symbol with a subscript group, e.g. V_{IL_MR}, t_{PW_MR}, P_{D(MAX)}.
# The lookbehind prevents picking a letter out of the middle of a \word command.
_SUBSCRIPT_SYMBOL = re.compile(r"(?<![A-Za-z])([A-Za-z])\s*_\s*\{\s*([A-Za-z_()]+?)\s*\}\s*")
# LaTeX font commands that simply wrap an argument, e.g. \mathrm{D(MAX)}.
_FONT_CMD = re.compile(
    r"\\(?:mathrm|mathsf|mathbf|mathit|text|mbox|it|bf|rm|sf|cal)\s*\{([^{}]*)\}",
    re.IGNORECASE,
)
# A degree-with-celsius token such as 5 ^ { \circ } \mathrm { C }.
_DEGREE = re.compile(r"\^\{?\\circ\}?", re.IGNORECASE)

# Known subscript-symbol bases (case-insensitive) that may carry _suffix so the
# exact-match ``retrieval_terms`` field can still emit the bare symbol.
_KNOWN_SYMBOL_BASES = frozenset({"vih", "vil", "voh", "vol", "rpu", "rpd", "tpw"})

# Spelled-out vocabulary added when the corresponding voltage-level symbol appears
# either in plain text or as a compact/underscored subscript alias.
_THRESHOLD_WORDS: dict[str, tuple[str, ...]] = {
    "vih": ("input threshold high",),
    "vil": ("input threshold low",),
    "voh": ("output high",),
    "vol": ("output low",),
}
_THRESHOLD_SYMBOL = re.compile(r"\bV(?:IH|IL|OH|OL)\b", re.IGNORECASE)
_PIN = re.compile(r"\bpin\s*(\d+)\b|引脚\s*(\d+)", re.IGNORECASE)
_BALL = re.compile(r"\bball\s*([A-Z]\d+)\b", re.IGNORECASE)

_ALIASES: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = (
    (re.compile(r"\btPLH\b", re.IGNORECASE), ("propagation delay", "传播延迟")),
    (re.compile(r"\btPHL\b", re.IGNORECASE), ("propagation delay", "传播延迟")),
    (re.compile(r"\bSchmitt(?:\s*-?\s*trigger)?\b", re.IGNORECASE), ("施密特触发",)),
    (re.compile(r"施密特"), ("Schmitt trigger",)),
    (
        re.compile(r"\b(?:open[ -]?drain|open[ -]?collector|OD|OC)\b", re.IGNORECASE),
        ("open drain", "open collector", "开漏", "开集"),
    ),
    (re.compile(r"开漏|开集"), ("open drain", "open collector", "OD", "OC")),
    (re.compile(r"\bpull[ -]?up\b", re.IGNORECASE), ("上拉",)),
    (re.compile(r"\bpull[ -]?down\b", re.IGNORECASE), ("下拉",)),
    (re.compile(r"上拉"), ("pull-up",)),
    (re.compile(r"下拉"), ("pull-down",)),
    # I²C -> I2C is a pure spelling normalisation; SMBus and PMBus are distinct
    # protocols and must not be cross-listed as synonyms.
    (re.compile(r"\bI²C\b"), ("I2C",)),
    # Classification vocabulary used by schematic-review questions.  Keeping both
    # directions lets a Chinese query match an English manual and vice versa.
    (
        re.compile(
            r"\b(?:tri[- ]?state|3[- ]?state|high[- ]?impedance|hi[- ]?z)\b|三态|高阻",
            re.IGNORECASE,
        ),
        ("tri-state", "3-state", "high-impedance", "Hi-Z", "三态", "高阻态"),
    ),
    (
        re.compile(r"\bBus[ -]?Hold\b|总线保持", re.IGNORECASE),
        ("Bus Hold", "bus-hold", "总线保持"),
    ),
    (
        re.compile(r"\bP[ -]?Channel\b|P\s*沟道", re.IGNORECASE),
        ("P-channel", "P-Channel", "P沟道"),
    ),
    (
        re.compile(r"\bN[ -]?Channel\b|N\s*沟道", re.IGNORECASE),
        ("N-channel", "N-Channel", "N沟道"),
    ),
    (
        re.compile(r"\blevel[ -]?(?:translator|shifter|translation)\b|电平转换", re.IGNORECASE),
        ("level translator", "level shifter", "电平转换", "电平转换器"),
    ),
    (re.compile(r"阈值"), ("threshold",)),
    (re.compile(r"额定"), ("rated", "rating")),
    (re.compile(r"材质|陶瓷"), ("material", "ceramic")),
    (re.compile(r"连接器"), ("connector",)),
)


def enrich_retrieval_text(text: str) -> str:
    """Keep source text intact and append bounded aliases useful for lexical search."""
    original = text.strip()
    aliases = _collect_aliases(original)
    unique = _unique(aliases, original)
    return original if not unique else f"{original}\nSearch aliases: {' | '.join(unique)}"


def normalize_query(query: str) -> str:
    """Enrich a user query exactly like a chunk, keeping it idempotent.

    Returns the original query unchanged when nothing new is derived. When an
    existing trailing ``Search aliases:`` line is present it is replaced rather
    than appended a second time, so re-normalising never duplicates aliases.
    """
    original = query.strip()
    if not original:
        return original
    unique = _unique(_collect_aliases(original), original)
    if not unique:
        return original
    body, _, _ = original.partition("\nSearch aliases:")
    return f"{body.rstrip()}\nSearch aliases: {' | '.join(unique)}"


def retrieval_terms(text: str) -> list[str]:
    """Extract stable exact-match terms for the ES keyword boost field.

    Recognises bare symbols (``tPLH``, ``VIH``, units), symbols carried inside a
    LaTeX subscript (``V_{IL_MR}`` -> ``vil``) and keeps the existing unit
    canonicalisation behaviour.
    """
    normalized = unicodedata.normalize("NFKC", text).replace("µ", "μ")
    terms = [match.group(0).casefold() for match in _SYMBOL.finditer(normalized)]
    terms.extend(
        match.group(0).replace("u", "μ").replace("µ", "μ").casefold()
        for match in _UNIT.finditer(normalized)
    )
    terms.extend(_suffix_symbol_terms(normalized))
    return _unique(terms, "")


def _collect_aliases(text: str) -> list[str]:
    """Return every bounded alias derivable from ``text``, in order."""
    aliases: list[str] = []
    original = text.strip()
    for pattern, values in _ALIASES:
        if pattern.search(original):
            aliases.extend(values)
    for unit in _UNIT.findall(original):
        canonical = unit.replace("u", "μ").replace("µ", "μ").lower()
        aliases.extend(_unit_aliases(canonical))

    for match in _PIN.finditer(original):
        number = match.group(1) or match.group(2)
        aliases.extend((f"pin {number}", f"引脚{number}", f"P{number}"))
    for match in _BALL.finditer(original):
        ball = match.group(1)
        aliases.extend((f"ball {ball}", f"BGA {ball}", f"球{ball}"))

    symbol_aliases: list[str] = []
    for span in _math_spans(original):
        symbol_aliases.extend(_math_symbol_aliases(span))
        aliases.extend(_ocr_numbers(span))
    aliases.extend(symbol_aliases)
    aliases.extend(_semantic_aliases(original, symbol_aliases))
    return aliases


def _math_spans(text: str) -> list[str]:
    spans: list[str] = []
    for match in _MATH.finditer(text):
        span = match.group(1) or match.group(2)
        if span is not None:
            spans.append(span)
    return spans


def _math_symbol_aliases(span: str) -> list[str]:
    """Turn LaTeX subscript symbols into compact and underscore-spelt aliases."""
    cleaned = _FONT_CMD.sub(r"\1", span)
    cleaned = _SPACE.sub("", cleaned).replace("\\_", "_")
    aliases: list[str] = []
    for match in _SUBSCRIPT_SYMBOL.finditer(cleaned):
        base, sub = match.group(1), match.group(2)
        compact = base + re.sub(r"[^A-Za-z0-9]", "", sub)
        underscored = base + "_" + re.sub(r"[^A-Za-z0-9_]", "", sub)
        aliases.append(compact)
        aliases.append(underscored)
    return aliases


def _ocr_numbers(span: str) -> list[str]:
    """Restore OCR-digit runs inside math (e.g. '1 2 5' -> '125', '2. 0 8 3' -> '2.083').

    Only ever called on a ``$...$`` span, so ordinary text numbers are never merged.
    """
    compact = _SPACE.sub("", span)
    compact = _DEGREE.sub("", compact)
    return re.findall(r"\d+(?:\.\d+)?", compact)


def _semantic_aliases(text: str, symbol_aliases: list[str]) -> list[str]:
    """Bounded general synonyms triggered by the symbols/terms actually present."""
    lower = text.casefold()
    joined = " ".join(symbol_aliases).casefold()
    aliases: list[str] = []
    if (
        "power dissipation" in lower
        or "pdmax" in joined
        or "pdmax" in lower
        or re.search(r"p\s*_\s*d\b", lower)
    ):
        aliases.append("maximum power dissipation")
    for match in _THRESHOLD_SYMBOL.finditer(text):
        aliases.extend(_THRESHOLD_WORDS[match.group(0).casefold()])
    for symbol, values in _THRESHOLD_WORDS.items():
        if symbol in joined:
            aliases.extend(values)
    if "tpw" in joined or re.search(r"pulse\s*width", lower):
        aliases.append("pulse width")
    if "rpu" in joined or re.search(r"pull[- ]?up", lower):
        aliases.append("pull-up")
    if re.search(r"reset\s*period", lower):
        aliases.append("reset period")
    return aliases


def _suffix_symbol_terms(normalized: str) -> list[str]:
    r"""Emit the bare symbol for LaTeX subscripts such as ``V_{IL\_MR}``.

    LaTeX escaping is undone first (``\_`` -> ``_``, un-wrapped ``\mathrm``)
    so the subscript body ``IL_MR`` scans cleanly.
    """
    cleaned = _FONT_CMD.sub(r"\1", normalized).replace("\\_", "_")
    terms: list[str] = []
    for match in _SUBSCRIPT_SYMBOL.finditer(cleaned):
        base, sub = match.group(1), match.group(2)
        first = base + sub.split("_")[0].strip("()")
        compact = base + re.sub(r"[^A-Za-z0-9]", "", sub)
        for candidate in (first, compact):
            if candidate.casefold() in _KNOWN_SYMBOL_BASES:
                terms.append(candidate.casefold())
    return terms


def _unit_aliases(unit: str) -> tuple[str, ...]:
    return {
        "μs": ("us", "microsecond", "微秒"),
        "μa": ("uA", "microampere", "微安"),
        "μv": ("uV", "microvolt", "微伏"),
        "μf": ("uF", "microfarad", "微法"),
        "μh": ("uH", "microhenry", "微亨"),
    }.get(unit, ())


def _unique(values: list[str], source: str) -> list[str]:
    seen = {value.casefold() for value in _SPACE.sub(" ", source).split("|")}
    result: list[str] = []
    for value in values:
        normalized = _SPACE.sub(" ", value).strip()
        if normalized and normalized.casefold() not in seen:
            seen.add(normalized.casefold())
            result.append(normalized)
    return result
