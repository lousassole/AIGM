# Appearance: the pool, looks, avatars, and the character creator

The GM curates a pool of parts, colors, and proportions. Players and designers build looks from it. A look dresses the player, a generated NPC, or a cast character.

## The pool
`content/appearance/catalog.json`:
- **Slots**, in draw order: legs, body, top, eyes, brows, nose, mouth, facial hair, hair, headwear, accessory. Each belongs to the body or the head group. Body, eyes, and mouth are required.
- **Parts**: `{slot, name, tags, describe, matches, draw, status}`.
  - `draw` lists shapes in avatar space (x right, y down, head centered at (0, −12)): `circle`, `rect`, `polygon`, `line`, `arc`. A shape takes its color from a channel (`skin`, `hair`, `eyes`, `primary`, `secondary`, with optional `shade` and `alpha`) or a fixed `#rrggbb`.
  - **Pre-drawn art:** a draw entry may be `{"texture": asset_id, "rect": [x, y, w, h]}`. The asset must be an approved image in the UI asset registry, so pre-drawn faces and face parts pass the same hash-pinned review as other art.
  - `matches` ties a part to generated traits (hair style, dress, build, marks), so generated NPCs look like their description.
- **Channels**: palettes. Skin, hair, and eye colors come from the palette only. Clothing channels are marked `free` and also accept any `#rrggbb`.
- **Morphs**: height, build, and head size, each with a range. A 2D avatar scales by them. Each also names the `blend_shape` a 3D mesh would drive, so the same look data serves a 3D game.
- **Presets**: named starting looks.
- **Tags**: the tag list (`fantasy`, `gothic`, `street` in the starter), each with a description. The GM adds tags with `appearance_tag`.

The starter ships 46 shape-drawn parts as placeholder art, 4 presets, and 5 palettes. Sixteen parts carry tags; the body, face, and plain clothing carry none.

## Tags and filters
A part lists the settings it belongs to in `tags`. A part without tags fits every setting.

A tag filter is `{"allow": [...], "block": [...]}`. A part passes the filter when both rules hold:
1. The part has no blocked tag.
2. The part has no tags, or `allow` is empty, or the part shares a tag with `allow`.

Two places hold a filter:
- **A template** (`appearance_tags`): the characters it generates wear only parts that pass. The three shipped templates allow `fantasy`, `gothic`, and `street`.
- **A campaign** (`content/appearance/campaigns.json`, set by the GM with `appearance_campaign_tags`). The campaign is the active lore world, or `default` without one.

The campaign filter applies to:
- the character creator: parts, presets, randomize, the saved character, and offers;
- player offers collected with `appearance_collect`;
- approving a look for the campaign, and using a look with `npc_generate` or `character_appearance`;
- characters from a template without `appearance_tags`.

A look outside the filter is refused the same way as a look with an unapproved part. Promotion to the global pool applies no filter, because the global pool serves every campaign; each campaign still checks the look on use.

The tools refuse a filter with an unknown tag, or one that leaves a required slot without parts. `appearance_pool` and `appearance_look_check` take a `campaign` to show or check against its filter.

## Looks
A look is `{"parts": {slot: part_id}, "colors": {channel: palette id or #rrggbb}, "morphs": {id: value}}`. A valid look uses approved parts in the right slots, fills required slots, and keeps colors and morphs in range. `appearance_look_check` validates one and describes it in words.

## Who changes what
| item | who proposes | who decides |
| --- | --- | --- |
| a part | `art`, `gm`, `coding`, `director`, `agent` roles (`appearance_part_save`; saved as submitted) | gm (`appearance_part_decide`: approve, reject, remove) |
| a saved look | any authoring role (`appearance_look_save`), or a player from the creator | gm, per campaign (`character_decide` with `kind=looks`) |
| the tag list, a campaign's tag filter | gm only (`appearance_tag`, `appearance_campaign_tags`) | applied at once |
| a cast character's look | gm or director (`character_appearance`) | applied at once; the avatar updates in the game |

Editing an approved part or look returns it to review. A required slot always keeps at least one approved part.

## Characters
- `npc_generate` gives each character a look that matches its described traits: build, height, skin, hair style and color, eyes, dress, and marks. A scar or gold tooth appears only when the description has one. `look_id` uses an approved saved look instead.
- The look's description goes into the character's brief ("Looks: tall, stocky build, tan skin, ...").
- Casting from the pool spawns the avatar with an `appearance` component.

## In the game
- `GMAvatar` draws a look. `GMAppearanceComponent` puts one on an entity, survives checkpoints and saves, and can change at runtime.
- An entity with a look gets the `gm_avatar_active` meta; the starter's own actor drawings then leave the body to the avatar.
- A look that stops validating (a part lost approval) falls back to the default look instead of failing.

## The character creator
Open it with **C** in the vertical slice or the open world (action `open_character`).
- Pick a category (presets, each slot, each color, each proportion), then an option. The preview updates at once. Invalid choices are refused.
- The creator lists only parts and presets that pass the campaign's tag filter. A saved character that no longer passes falls back to a look that does.
- Randomize, name the character, then **Use this look**. The character is stored in the active profile and the player's avatar changes.
- On a clothing color (main or trim), a color picker appears under the options. Any color it gives becomes the channel's free `#rrggbb` color and shows as the chosen "Custom" option. Skin, hair, and eyes stay palette-only.
- **Offer to the pool** writes the look to `content/appearance/inbox/`. This works only while that folder exists (`./setup.sh` can create it). `appearance_collect` files each valid offer as a submitted look by "player" for the GM to review; invalid offers are dropped with the reason. At most 20 offers wait at once.

## GM restyling in the game
With GM tools on (`GMAppearance.gm_tools`, on in debug builds), the GM restyles an NPC in the same screen: **R** in the open world opens it on the nearest NPC with a look (`GMAppearance.open_creator_for(entity)`).
- The title reads "Restyle <name>"; the name field and the offer button hide. The NPC's name belongs to its character sheet.
- **Use this look** changes the NPC's appearance component (saved with the entity), publishes `appearance.restyled` with the NPC as `entity_id`, and closes. The player's own character is untouched.
- The campaign's tag filter applies, as for the player.
- An agent playing the NPC observes the event, sees `appearance` (`spec` and `text`) in its state, and its living sheet picks the look up through `body.json`; its brief then describes the new look.
- `character_appearance` remains the tool path for the same change.

## Limits
- The shipped parts are simple shapes. Replace or extend them with approved image assets.
- 3D is data only: morphs carry blend shape names, but the starter has no 3D mesh or sculpting user interface.
- The game applies the campaign filter to the player only. NPC looks are filtered when the GM's tools generate or restyle them; an NPC cast before a filter change keeps its look.
- A template filter replaces the campaign filter for generation; the two do not combine.
