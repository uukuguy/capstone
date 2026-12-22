"""Classify decimal positions. No task selection, inference or formula evaluation."""

import re

from .reader_policy import NEEDS_BASIS


_SYMBOL = r"[a-zA-Zα-ωΑ-Ω]"
_VARIABLE = (rf"(?:{_SYMBOL}|\\(?:alpha|beta|gamma|delta|epsilon|zeta|eta|theta|iota|kappa|lambda|mu|nu|xi|"
             r"omicron|pi|rho|sigma|tau|upsilon|phi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|"
             r"Upsilon|Phi|Psi|Omega))")
_INTERVAL = re.compile(rf"(?<![\w.,+\-])([0-9]{{1,9}})[ \t]*[<≤][ \t]*({_VARIABLE})[ \t]*[<≤][ \t]*"
                       r"([0-9]{1,9})(?![\d%％]|[.]\d)")
_BOUNDARY = re.compile(rf"(?<![\w\\])({_VARIABLE})[ \t]*[=<>≤≥][ \t]*([0-9]{{1,9}})(?![\d%％]|[.]\d|[ \t]*[A-Za-z])")
_COEFFICIENT = re.compile(rf"\{{[1-9](?:\\[A-Za-z]{{1,32}}\{{{_SYMBOL}{{1,16}}\}}|{_SYMBOL}{{1,16}})\}}")


_FACTOR = re.compile(
    rf"(?:{_VARIABLE}|\\(?:dot|ddot)\{{{_VARIABLE}\}})(?![a-zA-Z])"
    rf"(?:_(?:{_VARIABLE}|\{{{_VARIABLE}\}}))?(?:\^(?:[1-9]|\{{[1-9]\}}))?")
_CASE = re.compile(r"^[ \t]*[-*+][ \t]+([^:：\n]{1,128})[:：]")
_COMPARISON = re.compile(r"(.{1,32}?)(等于|小于|大于|低于|高于|超过|为|[<=>])([0-9])")
_BETWEEN = re.compile(r"(.{1,32}?)(?:介于|位于|在)([0-9])(?:和|与|到|至)([0-9])(?:之间)?")
_INFIX = re.compile(rf"([0-9])<({_VARIABLE})<([0-9])")


def _homogeneous(line):
    """A sum of symbolic monomials equal to zero. No measured constants."""
    body = line.strip()
    if not 5 <= len(body) <= 1024 or body.count("=") != 1:
        return False
    for prefix, suffix in (("$$", "$$"), (r"\[", r"\]"), ("$", "$"), (r"\(", r"\)")):
        if body.startswith(prefix) and body.endswith(suffix):
            body = body[len(prefix):-len(suffix)].strip()
            break
    else:
        if "\\" not in body:
            return False
    lhs, rhs = body.split("=")
    terms = re.split(r"[+-]", lhs)
    if rhs.strip() != "0" or len(terms) < 2:
        return False
    for term in terms:
        term = re.sub(r"^[1-9]", "", term.strip()).lstrip()
        if not term:
            return False
        cursor = 0
        while cursor < len(term):
            factor = _FACTOR.match(term, cursor)
            if not factor:
                return False
            cursor = factor.end()
            while cursor < len(term) and term[cursor].isspace():
                cursor += 1
    return True


def _condition(title):
    """Return a common subject and an integer interval or endpoint relation."""
    title = re.sub(r"[\s$]|\*\*", "", title).removeprefix("当").removesuffix("时")
    if m := _INFIX.fullmatch(title):
        return m[2], "interval", m[1], m[3]
    if m := _BETWEEN.fullmatch(title):
        name, lo, hi = m.groups()
        clause = "interval", lo, hi
    elif m := _COMPARISON.fullmatch(title):
        name, op, point = m.groups()
        relation = "<" if op in ("<", "小于", "低于") else ">" if op in (">", "大于", "高于", "超过") else "="
        clause = relation, point, point
    else:
        return None
    if not (name.isalpha() or re.fullmatch(_VARIABLE, name)):
        return None
    return (name, *clause)


def _definition_positions(text):
    """Accept only complete, contiguous case headings. Never exempt the following explanation."""
    group = []
    positions = set()
    for row in re.finditer(r"(?m)^.+$", text):
        line = row[0]
        if _homogeneous(line):
            positions.update(row.start() + i for i, c in enumerate(line) if c.isdecimal())
        label = _CASE.match(line)
        case = _condition(label[1]) if label else None
        if not case or not label:
            group.clear()
            continue
        if group and (group[-1][0][0] != case[0] or group[-1][2] + 1 != row.start()):
            group.clear()
        first = row.start() + label.start(1)
        group.append((case, [first + i for i, c in enumerate(label[1]) if c.isdecimal()], row.end()))
        group = group[-4:]
        if len(group) < 4:
            continue
        lower, middle, upper, above = (clause[1:] for clause, _, _ in group)
        _, a, b = middle
        if (middle[0] == "interval" and a < b and lower in {("=", a, a), ("<", a, a)}
                and upper == ("=", b, b) and above == (">", b, b)):
            for _, digits, _ in group:
                positions.update(digits)
    return positions


def unbound_number(text, *, independent=False):
    """Require support for every unclassified decimal, including those after a definition."""
    if not re.search(r"\d", text):
        return False
    layout = set()
    for match in re.finditer(r"(?m)^[ \t]*(\d+)[.)、][ \t]+", text):
        layout.update(range(*match.span(1)))
    boundaries = set()
    for match in _INTERVAL.finditer(text):
        for i in (1, 3):
            boundaries.add((match[2], match[i]))
            layout.update(range(*match.span(i)))
    if boundaries:
        for match in _BOUNDARY.finditer(text):
            if match.groups() in boundaries:
                layout.update(range(*match.span(2)))
    for match in _COEFFICIENT.finditer(text):
        layout.add(match.start() + 1)
    definitions = _definition_positions(text)
    blocked = False
    for match in re.finditer(r"\d", text):
        i = match.start()
        role = "layout" if i in layout else "definition" if i in definitions else "value"
        blocked = NEEDS_BASIS[independent, blocked, role]
    return blocked
