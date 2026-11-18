extends RefCounted
class_name GMProgression
## Learning by doing (docs/PROGRESSION.md). A sheet system's `progression` rules module, when enabled, turns use
## into skill: a check exercises its skill, a blow the skill of its weapon style, a spell its school's skill.
## Exercise (gain formulas) gathers on the sheet; when it reaches `need` for the next rank, the rank rises (up to
## the system's max_skill_rank), the leftover carries over, and `raise_award` experience is granted.

static func module_for(sheet: GMSheetComponent) -> Dictionary:
    var m := GMRules.for_system(sheet.system_id, "progression")
    return m if not m.is_empty() and bool(m.get("enabled", true)) else {}

## One use of a skill. kind: check, attack, or cast; names: the gain formula's names (success, hit, cost...).
## Returns the ranks gained.
static func used(sheet: GMSheetComponent, kind: String, skill: String, names: Dictionary = {}) -> int:
    if sheet == null or skill.is_empty() or not sheet.skills.has(skill):
        return 0
    var module := module_for(sheet)
    var formula: Variant = (module.get("gain", {}) as Dictionary).get(kind)
    if module.is_empty() or formula == null:
        return 0
    var rank := int(sheet.skills[skill])
    var n := names.duplicate()
    n["rank"] = float(rank)
    n["level"] = float(sheet.level)
    var gained := maxf(0.0, GMAdvancement.evaluate(str(formula), n))
    if gained <= 0.0:
        return 0
    var cap := int(GMSheetComponent.load_system(sheet.system_id).get("max_skill_rank", GMTuning.integer("sheets.default_max_skill_rank")))
    var pool := float(sheet.exercise.get(skill, 0.0)) + gained
    var raised := 0
    while rank < cap:
        var need := maxf(1.0, GMAdvancement.evaluate(str(module.get("need", "10")), {"rank": float(rank), "level": float(sheet.level)}))
        if pool < need:
            break
        pool -= need
        rank += 1
        raised += 1
        sheet.skills[skill] = rank
        sheet.emit_event(&"skill_improved", {"skill": skill, "rank": rank, "by": "use"})
        var xp := GMAdvancement.evaluate(str(module.get("raise_award", "0")), {"rank": float(rank), "level": float(sheet.level)})
        if xp > 0.0:
            sheet.gain_xp(xp, "practice: %s %d" % [skill, rank])
    sheet.exercise[skill] = pool if rank < cap else 0.0
    sheet.mark_changed()
    return raised

## The skill a weapon style exercises, or "".
static func attack_skill(sheet: GMSheetComponent, style: String) -> String:
    return str((module_for(sheet).get("attack_skills", {}) as Dictionary).get(style, ""))

## Progress toward the next rank of each exercised skill: {skill: {rank, exercise, need}}.
static func progress_of(sheet: GMSheetComponent) -> Dictionary:
    var module := module_for(sheet)
    var out := {}
    if module.is_empty():
        return out
    for skill in sheet.exercise:
        var rank := int(sheet.skills.get(skill, 0))
        out[skill] = {"rank": rank, "exercise": snappedf(float(sheet.exercise[skill]), 0.01),
            "need": GMAdvancement.evaluate(str(module.get("need", "10")), {"rank": float(rank), "level": float(sheet.level)})}
    return out
