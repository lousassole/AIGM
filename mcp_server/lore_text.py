"""Narration for a simulated history. Facts come from the simulation; text never adds facts.

Template narration works with no model. An LLM may rewrite single events through
narration_request / narration_set, and check_narration rejects prose that names unknown entities
or years in the future.
"""
import random
from typing import Dict, List, Optional, Any

# --------------------------------------------------------------- Narrative Templates
# ---------------------------------------------------------------

class NarrativeTemplateEngine:
    """
    Translates raw simulation events into narrative text using templates with
    variable substitution and random variance.
    """
    def __init__(self, templates: Optional[Dict[str, List[str]]] = None):
        # templates: { "event_type": ["Template A {name}...", "Template B {name}..."] }
        self.templates = templates or {}

    def render(self, event_type: str, context: Dict[str, Any]) -> str:
        """Renders a template for the given event type using the provided context."""
        options = self.templates.get(event_type)
        if not options:
            return f"Event {event_type} occurred."
        
        template = random.choice(options)
        try:
            return template.format(**context)
        except KeyError as e:
            return f"Event {event_type} occurred (missing context: {e})"

    def add_template(self, event_type: str, template: str):
        if event_type not in self.templates:
            self.templates[event_type] = []
        self.templates[event_type].append(template)

# Global instance for the simulation
_engine = NarrativeTemplateEngine()
def get_engine() -> NarrativeTemplateEngine:
    return _engine



def fig_ref(h: dict, fid: str | None) -> str:
    if not fid or fid not in h["figures"]:
        return "an unknown figure"
    f = h["figures"][fid]
    return f["name"] + (f" {f['epithet']}" if f["epithet"] else "")


def civ_ref(h: dict, cid: str | None) -> str:
    return h["civs"][cid]["name"] if cid in h["civs"] else "an unknown realm"


def site_ref(h: dict, sid: str | None) -> str:
    return h["sites"][sid]["name"] if sid in h["sites"] else "an unknown place"


def _names(h, ids, fn):
    out = [fn(h, i) for i in ids]
    return out[0] if len(out) == 1 else (", ".join(out[:-1]) + " and " + out[-1] if out else "none")


def describe(h: dict, e: dict) -> str:
    """One factual sentence for an event, built only from recorded facts."""
    t, d = e["type"], e["data"]
    c = [civ_ref(h, x) for x in e["civs"]]
    f = [fig_ref(h, x) for x in e["figures"]]
    s = [site_ref(h, x) for x in e["sites"]]
    C = lambda i=0: c[i] if len(c) > i else "a realm"
    F = lambda i=0: f[i] if len(f) > i else "a figure"
    S = lambda i=0: s[i] if len(s) > i else "a place"
    if t == "civ_founded":
        return f"{C()} was founded around {S()}."
    if t == "ruler_accession":
        how = {"founding": "founded the realm as", "inheritance": "inherited the realm as", "election": "was elected",
               "usurpation": "seized power as"}.get(d.get("how"), f"took power by {d.get('how')} as")
        if d.get("how") == "election":
            return f"{F()} was elected {d.get('title')} of {C()}."
        return f"{F()} {how} {d.get('title')} of {C()}." if d.get("how") in ("founding", "inheritance", "usurpation") \
            else f"{F()} became {d.get('title')} of {C()} by {d.get('how')}."
    if t == "ruler_death":
        return f"{F()}, ruler of {C()}, died of {d.get('cause')}."
    if t == "death":
        return f"{F()} of {C()} died of {d.get('cause')}."
    if t == "assassination":
        return f"{F(1)} murdered {F(0)}, ruler of {C()}."
    if t == "succession_crisis":
        return f"{C()} fell into dispute over the throne, and {F()} prevailed."
    if t == "marriage":
        return f"{F(0)} of {C(0)} married {F(1)}" + (f" of {C(1)}." if d.get("cross_civ") and len(c) > 1 else ".")
    if t == "birth":
        return f"{F(0)} was born, child of {F(1)} and {F(2)}."
    if t == "site_grew":
        return f"{S()} grew into a {d.get('to')}."
    if t == "site_founded":
        return f"{C()} founded {S(0)}, a colony of {S(1)}."
    if t == "site_destroyed":
        if d.get("cause") == "war":
            return f"{civ_ref(h, d.get('by'))} razed {S()}."
        if d.get("cause") == "beast":
            return f"{d_beast(h, d)} destroyed {S()}."
        return f"{S()} was destroyed by {d.get('cause')}."
    if t == "site_conquered":
        return f"{civ_ref(h, d.get('by'))} conquered {S()} from {civ_ref(h, d.get('lost_by'))}."
    if t == "plague":
        return f"A plague struck {C()} and killed {d.get('deaths')} people."
    if t == "famine":
        return f"Famine gripped {C()}."
    if t == "disaster":
        return f"A {d.get('kind')} struck {S()}."
    if t == "prosperity":
        return f"{C()} enjoyed a season of plenty."
    if t == "hero_rises":
        return f"{F()} rose to fame in {C()}."
    if t == "hero_deed":
        return f"{F()} {d.get('deed')}."
    if t == "hero_fell":
        return f"{F()} fell in battle against {d_beast(h, d)}."
    if t == "legend":
        return f"{F()} became a legend of {C()}."
    if t == "discovery":
        return f"{F()} of {C()} found {d.get('what')}."
    if t == "beast_appears":
        return f"{d_beast(h, d, kind=True)} appeared near {S()}."
    if t == "beast_attack":
        return f"{d_beast(h, d)} attacked {S()}."
    if t == "beast_slain":
        fate = ", and died of the wounds" if d.get("hero_died") else ""
        return f"{F()} slew {d_beast(h, d)} near {S()}{fate}."
    if t == "war_declared":
        return f"{C(0)} declared war on {C(1)}, citing {d.get('casus')}."
    if t == "battle":
        win = civ_ref(h, d.get("winner"))
        return f"{win} won a battle near {S()} in the war between {C(0)} and {C(1)}."
    if t == "peace":
        terms = d.get("terms")
        if d.get("winner"):
            return f"{C(0)} and {C(1)} made peace; {civ_ref(h, d['winner'])} won by {terms}."
        return f"{C(0)} and {C(1)} made peace without a winner."
    if t == "war_end":
        return f"The war ended with {d.get('reason')}."
    if t == "alliance":
        return f"{C(0)} and {C(1)} swore an alliance."
    if t == "alliance_broken":
        return f"The alliance between {C(0)} and {C(1)} ended."
    if t == "civil_war":
        return f"Civil war broke out in {C()}."
    if t == "ruler_deposed":
        return f"{F()} was deposed as ruler of {C()}."
    if t == "civ_split":
        return f"{civ_ref(h, d.get('child'))} broke away from {civ_ref(h, d.get('parent'))} under {F()}."
    if t == "civ_fell":
        return f"{C()} fell, and its settlements were abandoned."
    return f"{t.replace('_', ' ')} occurred."


def d_beast(h: dict, d: dict, kind: bool = False) -> str:
    b = h["beasts"].get(d.get("beast"))
    if not b:
        return "a beast"
    return f"the {b['kind']} {b['name']}" if kind or True else b["name"]


def line(h: dict, e: dict) -> str:
    text = h.get("narration", {}).get(e["id"]) or describe(h, e)
    return f"Year {e['year']}: {text}"


def pages(lines: list[str], size: int = tuning.current("lore.page_chars")) -> list[str]:
    out, cur = [], ""
    for ln in lines:
        if cur and len(cur) + len(ln) + 1 > size:
            out.append(cur)
            cur = ""
        cur = (cur + "\n" + ln) if cur else ln
    if cur:
        out.append(cur)
    return out or [""]


def _visible(h: dict, upto: int | None):
    return [e for e in h["events"] if upto is None or e["year"] <= upto]


def chronicle(h: dict, civ_id: str, upto: int | None = None, min_importance: int = 2) -> list[str]:
    return [line(h, e) for e in _visible(h, upto) if civ_id in e["civs"] and e["importance"] >= min_importance]


def biography(h: dict, fid: str, upto: int | None = None) -> list[str]:
    f = h["figures"][fid]
    head = f"{fig_ref(h, fid)}, a {f['race']} of {civ_ref(h, f['civ'])}, born in year {f['birth']}."
    if f["death"] is not None and (upto is None or f["death"] <= upto):
        head += f" Died in year {f['death']} of {f['cause']}."
    out = [head]
    out += [line(h, e) for e in _visible(h, upto) if fid in e["figures"] and e["importance"] >= 2 and e["type"] != "birth"]
    return out


def gazetteer(h: dict, sid: str, upto: int | None = None) -> list[str]:
    s = h["sites"][sid]
    state = "now a ruin" if s["type"] == "ruin" else f"a {s['type']} of {civ_ref(h, s['civ'])}"
    out = [f"{s['name']}, {state}, founded in year {s['founded']}."]
    out += [line(h, e) for e in _visible(h, upto) if sid in e["sites"] and e["importance"] >= 2]
    return out


def war_history(h: dict, wid: str, upto: int | None = None) -> list[str]:
    w = h["wars"][wid]
    out = [f"The war between {civ_ref(h, w['aggressor'])} and {civ_ref(h, w['defender'])}, begun in year {w['started']} over {w['casus']}."]
    out += [line(h, e) for e in _visible(h, upto) if e["war"] == wid]
    return out


def make_books(h: dict, year_written: int | None = None) -> list[dict]:
    """Build the book list. A book never mentions events after year_written."""
    yw = h["year"] if year_written is None else min(year_written, h["year"])
    books = []

    def add(bid, title, kind, subject, lines):
        books.append({"id": bid, "title": title, "kind": kind, "subject": subject, "year_written": yw, "pages": pages(lines)})

    for cid in sorted(h["civs"]):
        if h["civs"][cid]["founded"] <= yw:
            add(f"chronicle_{cid}", f"Chronicle of {h['civs'][cid]['name']}", "chronicle", cid, chronicle(h, cid, yw))
    for wid in sorted(h["wars"]):
        if h["wars"][wid]["started"] <= yw:
            w = h["wars"][wid]
            add(f"war_{wid}", f"The War of {civ_ref(h, w['aggressor'])} and {civ_ref(h, w['defender'])}", "war", wid, war_history(h, wid, yw))
    for fid in sorted(h["figures"]):
        f = h["figures"][fid]
        if f["legendary"] and f["birth"] <= yw:
            add(f"bio_{fid}", f"The Life of {fig_ref(h, fid)}", "biography", fid, biography(h, fid, yw))
    places = [sid for sid in sorted(h["sites"]) if h["sites"][sid]["founded"] <= yw]
    gl = []
    for sid in places:
        gl += gazetteer(h, sid, yw)[:6]
    add("gazetteer", "Gazetteer of Settlements", "gazetteer", "all", gl)
    return books


# --------------------------------------------------------------- grounding check

_WORD = re.compile(r"\b[A-Z][a-zA-Z'-]+\b")
_ALLOWED = {"Year", "The", "A", "An", "In", "On", "At", "He", "She", "They", "It", "His", "Her", "Their", "After",
            "Before", "When", "While", "But", "And", "Then", "Of", "I", "As", "By", "For", "With", "Under", "Though",
            "Although", "Soon", "Later", "Once", "That", "Those", "These", "This", "Some", "Many", "All", "Within",
            "During", "Beyond", "Across", "Over", "Through", "From", "To", "Until", "Since", "Yet", "So", "Still",
            "Even", "Each", "Every", "No", "Not", "Thus", "Now", "There", "Here", "Its", "One", "Two", "Three",
            "Winter", "Spring", "Summer", "Autumn", "Fire", "War", "Blood", "Death", "Famine", "Plague", "Civil"}


def known_words(h: dict, tables: dict) -> set[str]:
    words = {w for name in h["used_names"] for w in re.findall(r"[A-Za-z'-]+", name)}
    for govs in tables["titles"].values():
        for t in govs.values():
            words.add(t)
    for phrase in list(tables["epithets"].values()) + list(tables["monster_epithet"].values()):
        words |= set(re.findall(r"[A-Za-z'-]+", phrase))
    return {w.lower() for w in words}


def check_narration(h: dict, tables: dict, text: str, allowed_year_max: int | None = None) -> list[str]:
    """Return problems: capitalised words that name no known entity, and years past the present."""
    known = known_words(h, tables)
    limit = h["year"] if allowed_year_max is None else allowed_year_max
    problems = []
    for m in _WORD.finditer(text):
        w = m.group(0)
        if w in _ALLOWED or w.lower() in known:
            continue
        problems.append(f"unknown name '{w}'")
    for m in re.finditer(r"[Yy]ear (\d+)", text):
        if int(m.group(1)) > limit:
            problems.append(f"year {m.group(1)} is after year {limit}")
    return problems


def _title_words(tables: dict) -> set[str]:
    return {t.lower() for govs in tables["titles"].values() for t in govs.values()}


_VICTORY = re.compile(r"\b(won|wins|win|victory|victorious|triumph\w*|prevail\w*|conquer\w*|routed|crushed|vanquish\w*|"
                      r"overcame|overwhelmed|seized|slew|killed|murdered|defeated|beat|bested|drove off)\b", re.I)
_DEFEAT = re.compile(r"\b(lost|loses|lose|fell|fled|surrender\w*|yielded|retreat\w*|perished|succumbed|broke and ran)\b", re.I)
_PASSIVE = re.compile(r"\b(was|were|been|being|is|are)\s+(\w+\s+)?$", re.I)
_CLAUSE = re.compile(r"[.;!?]|,\s*(?:and|but|yet)\s+|\bbut\b|\bwhile\b|\bwhereas\b|\byet\b", re.I)


def outcome_sides(h: dict, e: dict) -> tuple[list[str], list[str]] | None:
    """(names of the side that won, names of the side that lost) for events with a clear result."""
    d, t = e["data"], e["type"]

    def civ(cid):
        c = h["civs"].get(cid)
        return [c["name"], c["short"]] if c else []

    def fig(fid):
        f = h["figures"].get(fid)
        return [f["name"]] if f else []

    def beast():
        b = h["beasts"].get(d.get("beast"))
        return [b["name"]] if b else []

    if t == "battle" and d.get("winner") in e["civs"] and len(e["civs"]) == 2:
        loser = next(c for c in e["civs"] if c != d["winner"])
        return civ(d["winner"]), civ(loser)
    if t in ("peace", "war_end") and d.get("winner") in e["civs"] and len(e["civs"]) == 2:
        loser = next(c for c in e["civs"] if c != d["winner"])
        return civ(d["winner"]), civ(loser)
    if t == "site_conquered":
        return civ(d.get("by")), civ(d.get("lost_by"))
    if t == "beast_slain" and e["figures"]:
        return fig(e["figures"][0]), beast()
    if t == "hero_fell" and e["figures"]:
        return beast(), fig(e["figures"][0])
    if t == "assassination" and len(e["figures"]) == 2:
        return fig(e["figures"][1]), fig(e["figures"][0])
    return None


def check_outcome(h: dict, e: dict, text: str) -> list[str]:
    """Reject a rewrite that hands the result to the wrong side. A heuristic: the subject of a verb of
    winning or losing is the side named last before the verb, and passive voice flips it."""
    sides = outcome_sides(h, e)
    if not sides:
        return []
    names = [(n, "win") for n in sides[0] if n] + [(n, "lose") for n in sides[1] if n]
    problems = []
    for clause in _CLAUSE.split(text):
        if not clause:
            continue
        for m in list(_VICTORY.finditer(clause)) + list(_DEFEAT.finditer(clause)):
            before = clause[:m.start()]
            mentions = [(mm.start(), side) for n, side in names for mm in re.finditer(r"\b" + re.escape(n) + r"\b", before, re.I)]
            if not mentions:
                continue
            subject = max(mentions)[1]
            wins = bool(_VICTORY.fullmatch(m.group(0)))
            if wins and _PASSIVE.search(before):
                wins = False
            if wins and subject == "lose":
                problems.append(f"'{m.group(0)}' gives the win to {sides[1][0]}, but {sides[0][0]} won")
            elif not wins and subject == "win":
                problems.append(f"'{m.group(0)}' gives the loss to {sides[0][0]}, but {sides[1][0]} lost")
    return list(dict.fromkeys(problems))


def check_event_narration(h: dict, tables: dict, event: dict, text: str) -> list[str]:
    """check_narration plus fact consistency for one event. A rewrite may name only the entities in
    the event's facts, may cite only the event's year, and may use only numbers present in the facts."""
    problems = check_narration(h, tables, text, allowed_year_max=event["year"])
    facts = describe(h, event)
    fact_words = {w.lower() for w in re.findall(r"[A-Za-z'-]+", facts)}
    known = known_words(h, tables)
    titles = _title_words(tables)
    for m in _WORD.finditer(text):
        w = m.group(0)
        low = w.lower()
        if w in _ALLOWED or low in titles or low in fact_words or low not in known:
            continue
        problems.append(f"'{w}' names something outside this event")
    allowed_numbers = set(re.findall(r"\d+", facts)) | {str(event["year"])}
    for num in re.findall(r"\d+", text):
        if num not in allowed_numbers:
            problems.append(f"number {num} is not in the facts")
    for m in re.finditer(r"[Yy]ear (\d+)", text):
        if int(m.group(1)) != event["year"]:
            problems.append(f"year {m.group(1)} is not the event year {event['year']}")
    problems += check_outcome(h, event, text)
    return list(dict.fromkeys(problems))


def narration_request(h: dict, min_importance: int = 3, limit: int = 40) -> list[dict]:
    pending = [e for e in h["events"] if e["importance"] >= min_importance and e["id"] not in h.get("narration", {})]
    return [{"event_id": e["id"], "year": e["year"], "facts": describe(h, e),
             "rule": "Rewrite as one or two vivid sentences. Use only the names and numbers in the facts."} for e in pending[:limit]]


def narration_set(h: dict, tables: dict, narrations: dict[str, str]) -> dict:
    accepted, rejected = [], {}
    store = h.setdefault("narration", {})
    ids = {e["id"]: e for e in h["events"]}
    for eid, text in narrations.items():
        if eid not in ids:
            rejected[eid] = ["unknown event"]
            continue
        problems = check_event_narration(h, tables, ids[eid], text)
        if len(text) > 400:
            problems.append("too long")
        if not problems:
            store[eid] = text
            accepted.append(eid)
        else:
            rejected[eid] = problems
    return {"accepted": accepted, "rejected": rejected}
