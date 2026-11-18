"""Dice, formulas, and checks shared by character sheets, the Director, and GM tools.

Dice expressions: terms joined by + or -. A term is a whole number or NdM with optional modifiers:
dlK (drop lowest K), dhK (drop highest K), klK / khK (keep lowest / highest K), ! (explode on the
highest face, at most 10 extra dice). Examples: "4d6dl1", "1d20+3", "2d6!+1d4-1", "3d10".

Formulas: arithmetic over named numbers with floor, ceil, round, min, max, abs, clamp. Evaluation
walks a whitelisted syntax tree; nothing else can run. Missing or non-numeric names count as 0.

Checks follow a sheet system's "checks" rule:
- total: roll `dice`, add attribute_mod(x) and skill_mod(s, x), compare with a difficulty class (dc).
- pool: roll attribute + skill dice of `sides`; each die >= success_at is a success (>= double_at counts
  twice); succeed when successes >= difficulty.
Every roll comes from a seeded stream, so a seed and label reproduce it exactly.
"""
from __future__ import annotations

import ast
import hashlib
import math
import random
import re
from typing import Any
import tuning

_TERM = re.compile(r"^(\d{1,3})d(\d{1,4})((?:dl|dh|kl|kh)\d{1,3})?(!)?$")
_FUNCS = {"floor": math.floor, "ceil": math.ceil, "round": round, "min": min, "max": max, "abs": abs,
          "clamp": lambda v, lo, hi: max(lo, min(hi, v))}


class DiceError(ValueError):
    pass


def rng_for(seed: Any, label: str) -> random.Random:
    """A seeded stream: the same seed and label always give the same rolls."""
    digest = hashlib.sha256(f"{seed}:{label}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def number(value: Any) -> float:
    """Any value as a finite number: missing, non-numeric, NaN, and infinite all become 0."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return v if math.isfinite(v) else 0.0


def _terms(expr: str) -> list[tuple[int, str]]:
    text = str(expr).replace(" ", "").lower()
    if not text or len(text) > tuning.current("dice.max_expression"):
        raise DiceError(f"a dice expression is 1 to {tuning.current('dice.max_expression')} characters")
    parts = re.findall(r"([+-]?)([^+-]+)", text)
    if "".join(s + t for s, t in parts) != text:
        raise DiceError(f"cannot read dice expression {expr!r}")
    return [(-1 if sign == "-" else 1, term) for sign, term in parts]


def validate_dice(expr: str) -> list[str]:
    try:
        for _, term in _terms(expr):
            if term.isdigit():
                continue
            m = _TERM.match(term)
            if not m:
                return [f"cannot read dice term {term!r}"]
            n, sides = int(m.group(1)), int(m.group(2))
            if not 1 <= n <= tuning.current("dice.max_dice") or not 2 <= sides <= tuning.current("dice.max_sides"):
                return [f"{term}: 1 to {tuning.current("dice.max_dice")} dice of 2 to {tuning.current("dice.max_sides")} sides"]
            if m.group(3) and int(m.group(3)[2:]) >= n + (0 if m.group(3)[0] == "d" else 1):
                return [f"{term}: keeps or drops too many dice"]
    except DiceError as exc:
        return [str(exc)]
    return []


def roll(expr: str, rng: random.Random) -> dict:
    """Roll an expression. Returns {expr, total, terms: [{term, dice, kept, value}], text}."""
    problems = validate_dice(expr)
    if problems:
        raise DiceError(problems[0])
    total = 0
    terms = []
    for sign, term in _terms(expr):
        if term.isdigit():
            total += sign * int(term)
            terms.append({"term": ("-" if sign < 0 else "") + term, "value": sign * int(term)})
            continue
        m = _TERM.match(term)
        n, sides, mod, explode = int(m.group(1)), int(m.group(2)), m.group(3), bool(m.group(4))
        dice = [rng.randint(1, sides) for _ in range(n)]
        extra = 0
        while explode and extra < tuning.current("dice.max_explosions") and dice.count(sides) > extra:
            dice.append(rng.randint(1, sides))
            extra += 1
        ordered = sorted(dice)
        kept = dice
        if mod:
            k = int(mod[2:])
            kept = {"dl": ordered[k:], "dh": ordered[:len(ordered) - k], "kl": ordered[:k], "kh": ordered[len(ordered) - k:]}[mod[:2]]
        value = sign * sum(kept)
        total += value
        terms.append({"term": ("-" if sign < 0 else "") + term, "dice": dice, "kept": kept, "value": value})
    text = " ".join(f"{t['term']}={t.get('dice', '')}{'→' + str(t['kept']) if 'kept' in t and t['kept'] != t['dice'] else ''}".rstrip("=")
                    if "dice" in t else t["term"] for t in terms)
    return {"expr": expr, "total": total, "terms": terms, "text": f"{text} = {total}"}


def pool(count: int, sides: int, success_at: int, rng: random.Random, double_at: int | None = None) -> dict:
    count = max(0, min(tuning.current("dice.max_dice"), int(number(count))))
    dice = [rng.randint(1, sides) for _ in range(count)]
    successes = sum((2 if double_at and d >= double_at else 1) for d in dice if d >= success_at)
    return {"dice": dice, "successes": successes, "text": f"{count}d{sides} {dice}: {successes} successes"}


# ---------------------------------------------------------------- formulas

def _check_node(node: ast.AST) -> None:
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Load, ast.Call,
               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd)
    if not isinstance(node, allowed):
        raise DiceError(f"formulas may not use {type(node).__name__}")
    if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
        raise DiceError("formulas use numbers only")
    if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name) or node.func.id not in _FUNCS or node.keywords):
        raise DiceError(f"formulas may call only {sorted(_FUNCS)}")
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and not (isinstance(node.right, ast.Constant) and abs(node.right.value) <= tuning.current("dice.max_power")):
        raise DiceError(f"powers above {tuning.current('dice.max_power')} are not allowed")
    for child in ast.iter_child_nodes(node):
        _check_node(child)


def parse_formula(text: str) -> ast.Expression:
    if not isinstance(text, (str, int, float)) or len(str(text)) > tuning.current("dice.max_formula"):
        raise DiceError(f"a formula is a string of at most {tuning.current("dice.max_formula")} characters")
    try:
        tree = ast.parse(str(text), mode="eval")
    except SyntaxError as exc:
        raise DiceError(f"cannot read formula {text!r}") from exc
    _check_node(tree)
    return tree


def formula_names(text: str) -> set[str]:
    return {n.id for n in ast.walk(parse_formula(text)) if isinstance(n, ast.Name) and n.id not in _FUNCS}


def evaluate(text: str, names: dict[str, Any]) -> float:
    """Evaluate a formula. Names missing from `names`, and NaN or non-numeric values, count as 0."""
    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            return number(names.get(node.id))
        if isinstance(node, ast.UnaryOp):
            return -ev(node.operand) if isinstance(node.op, ast.USub) else ev(node.operand)
        if isinstance(node, ast.Call):
            return float(_FUNCS[node.func.id](*[ev(a) for a in node.args]))
        a, b = ev(node.left), ev(node.right)
        op = type(node.op)
        if op in (ast.Div, ast.FloorDiv, ast.Mod) and b == 0:
            return 0.0  # division by zero yields 0, like a missing value
        return {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
                ast.FloorDiv: lambda: a // b, ast.Mod: lambda: a % b, ast.Pow: lambda: a ** b}[op]()
    return number(ev(parse_formula(text)))


# ------------------------------------------------------------------- checks

def check(sheet: dict, rule: dict, spec: dict, rng: random.Random) -> dict:
    """Resolve one check against a sheet. spec: {attribute, skill?, dc | difficulty, bonus?}.
    Uses the sheet's effective values (effects and GM overrides applied)."""
    attrs, skills = sheet.get("attributes", {}), sheet.get("skills", {})
    attr = str(spec.get("attribute", ""))
    skill = str(spec.get("skill", ""))
    if attr not in attrs:
        raise DiceError(f"unknown attribute {attr!r}")
    if skill and skill not in skills and skill not in rule.get("_skills", [skill]):
        raise DiceError(f"unknown skill {skill!r}")
    x, s = number(attrs.get(attr)), number(skills.get(skill, 0)) if skill else 0.0
    bonus = number(spec.get("bonus", 0))
    label = f"{attr}{'+' + skill if skill else ''}"
    if rule.get("style", "total") == "pool":
        result = pool(int(x + s + bonus), int(rule.get("sides", tuning.current("sheets.default_pool_sides"))), int(rule.get("success_at", tuning.current("sheets.default_success_at"))), rng, rule.get("double_at"))
        need = int(number(spec.get("difficulty", rule.get("default_difficulty", 1))))
        ok = result["successes"] >= need
        return {"style": "pool", "check": label, "success": ok, "score": result["successes"], "target": need,
                "margin": result["successes"] - need, "rolls": result["dice"],
                "text": f"{label}: {result['text']} vs {need} needed: {'success' if ok else 'failure'}"}
    base = roll(str(rule.get("dice", "1d20")), rng)
    edge = int(number(spec.get("edge", 0)))  # advantage (+1) keeps the better of two rolls, disadvantage (-1) the worse
    if edge:
        again = roll(str(rule.get("dice", "1d20")), rng)
        if (edge > 0 and again["total"] > base["total"]) or (edge < 0 and again["total"] < base["total"]):
            base = again
    mod = evaluate(rule.get("attribute_mod", "0"), {"x": x})
    smod = evaluate(rule.get("skill_mod", "s"), {"s": s, "x": x}) if skill else 0.0
    score = base["total"] + mod + smod + bonus
    dc = number(spec.get("dc", rule.get("default_dc", tuning.current("sheets.default_dc"))))
    ok = score >= dc
    crit = rule.get("critical")
    natural = base["terms"][0].get("kept", [None])[0] if base["terms"] and "kept" in base["terms"][0] else None
    if crit and natural is not None:
        if natural >= int(crit.get("success_at", 999)):
            ok = True
        if natural <= int(crit.get("failure_at", -1)):
            ok = False
    return {"style": "total", "check": label, "success": ok, "score": score, "target": dc, "margin": score - dc,
            "rolls": base["terms"][0].get("dice", []) if base["terms"] else [],
            "text": f"{label}: {base['text']} {mod:+g} {smod:+g}{f' {bonus:+g}' if bonus else ''} = {score:g} vs {dc:g}: {'success' if ok else 'failure'}"}


def opposed(sheet_a: dict, spec_a: dict, sheet_b: dict, spec_b: dict, rule: dict, rng: random.Random) -> dict:
    """Both sides roll; the higher score wins and the defender (b) wins ties."""
    a = check(sheet_a, rule, {**spec_a, "dc": -10**9, "difficulty": 0}, rng)
    b = check(sheet_b, rule, {**spec_b, "dc": -10**9, "difficulty": 0}, rng)
    winner = "a" if a["score"] > b["score"] else "b"
    return {"winner": winner, "a": a, "b": b, "margin": a["score"] - b["score"],
            "text": f"{a['check']} {a['score']:g} vs {b['check']} {b['score']:g}: {'attacker' if winner == 'a' else 'defender'} wins"}
