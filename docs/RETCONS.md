# Retcons: the in-game Mandela effect

A retcon changes the recorded past. Some witnesses do not follow the change. The player notices the gap.

## What changes and what does not
| Layer | After an approved retcon |
| --- | --- |
| Canon (lore history, narration, `content/canon/state.json`) | Changes. Godot's `GMCanon` picks it up at the next save or load, never mid-play. |
| Agents not listed as witnesses | Their memories are rewritten to match the record. |
| Witness agents | Keep the old version, so they argue with the record. |
| Printed books | Never change. A book file is never rewritten. Printing again in a later year adds new books, with the new canon, beside the old ones. |
| Player journal | Lives in checkpoints. Restoring a checkpoint from before the retcon brings back notes that use the old version. |
| Checkpoints | Never undo a retcon. The ledger sits outside the snapshot. |
| Director | Gets a pinned memory (wing `canon`, room `retcons`) with both versions and the witness list. |

## Types
| Type | Target | Rule |
| --- | --- | --- |
| `rename` | Lore entity id (figure, site, civ, beast) | At most 3 character edits, and at most a third of the name. "Berenstein" to "Berenstain" passes; a new name does not. |
| `detail` | Event id plus `field` (cause, deed, casus, kind, what) | Same small-edit rule. |
| `event_year` | Event id | Moves 1 or 2 years, only if history stays valid. |
| `text` | Key in `content/canon/texts.json` | Same small-edit rule. The slice uses `camp_title`, `camp_subtitle`, and `guard_title`. |

`large=true` lifts the small-edit rule when the GM wants an obvious change.

## Flow
1. `retcon_propose`. The proposal stays pending and previews the residue it would leave. With `propose_retcon` permission (off by default), the Director can propose too, one per decision.
2. `retcon_review` by the GM, with a gm role token once tokens exist. Approval re-checks the proposal against current canon, then applies it.
3. Approval is refused when no residue would survive. Residue is a printed book that holds the old text, a witness agent who remembers it, or a prop the GM attests to ("the torn banner behind the tent").

## Safeguards
- Approved retcons are capped at 3 per 24 hours by default. `retcon_pause` pauses them or changes the cap.
- The ledger is signed under `GM_INTEGRITY_KEY`, so every retcon is distinguishable from corruption.
- History validation runs after every retcon.
- **Reality anchor** (`GMCanon.reality_anchor = true`) announces every retcon openly. Offer it as an accessibility option. Some players experience silent changes as distressing or report them as bugs.
- Keep retcons inside the fiction. Never retcon anything that mirrors a real-world fact.

## Using canon in a game
- `GMCanon.text(key, fallback)` returns canonical game text. `GMCanon.lore_name(entity_id, fallback)` returns a renamed lore entity.
- Connect `GMCanon.canon_changed(key, old, new, retcon_id)` to refresh visible text.
- `GMCanon.note(text)` writes to the journal. The `journal` screen lists it, newest first.

## Limits
- A rename rewrites stored narration and agent memories by exact name match. A memory that paraphrases the name without using it stays unchanged.
- `GMCanon` reads canon at startup and at each save, load, checkpoint, and checkpoint restore. A retcon approved mid-session waits for the next one of those.
- The player journal is checkpoint data. A save slot that predates the journal provider holds no journal.
