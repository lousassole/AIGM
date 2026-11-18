# Director memory

A palace of wings, rooms, and entries. Stored per Director in `content/director_memory/<director_id>.json`.

## Structure
- **Wing:** a domain. A civilization id, `world`, or a plot line.
- **Room:** a topic inside a wing. Lore seeding uses `rulers`, `wars`, `sites`, `calamity`, `heroes`, `families`, `realm`.
- **Entry:** text (600 characters at most), importance 1-5, tick (game time), tags, links to entity ids, source, pinned flag.

## Use
1. `director_memory_map` shows wings, rooms, counts, and gists. Pick a wing and room.
2. `director_memory_recall(query, wing, room, link)` ranks entries. Score = 2 per keyword hit + 5 per linked entity id + importance + 2 x recency (half-life 50 ticks) + 1 if pinned. An entity id in the query counts as a link.
3. `director_memory_remember` stores a decision or observation. `director_memory_pin` protects an entry. `director_memory_forget` deletes one.
4. `director_memory_seed_from_lore` files major simulated events. A cursor per world makes repeats and `lore_advance` follow-ups add only new events.

## Recall
- Keywords are stemmed (`besieged`, `besieging`, `besiege` match) and weighted by rarity: a word found in few entries counts more.
- With an `embeddings` model route, `director_memory_embed` stores a vector per entry and recall adds similarity (weight 8, floor 0.35). A synonym such as "monarch" then finds "king". The endpoint must be loopback because memory text is private. Vectors belong to one model. Changing the model re-embeds on the next `director_memory_embed`.
- Without a route, or when the endpoint fails, recall falls back to keywords and says so (`mode`, `note`).

## Access
A wing is open, limited, or enforced.
- **Open:** no restriction.
- **Limited** (`director_memory_restrict(wing, readers)`): outside callers cannot see, recall, write, pin, or forget in the wing. The owner omits `caller` and sees everything. Caller ids are labels. An agent can claim any id or omit it.
- **Enforced** (`enforce=true`): each reader gets a secret token, shown once and stored as a hash. Every call on that wing, the owner's included, must pass `caller` and `token`. Omitting the caller grants nothing. Running the call again rotates all tokens. Give each token only to its own agent. Lore seeding still fills enforced wings because it runs inside the store.

Enforcement binds callers of the MCP tools and the Python API.

**Integrity.** Set `GM_INTEGRITY_KEY` (16 or more characters) in the server's environment. Every palace file is then signed with HMAC-SHA256, and a file edited outside the store fails closed, including an edit that lifts a wing's restriction. Adopt files saved before the key with `python mcp_server/tools/integrity.py sign`. Check them with `verify`. Memory files stay readable by design: nothing in the bundle is hidden, and the key exists only to stop unrecorded changes.

## Limits
- A room holds 40 entries. The least important, oldest unpinned entries fold into a gist of 10 short lines. A gist is lossy.
- Embedding quality depends on the model you route to. Measure it with `director_memory_eval`: a built-in paraphrase set reports recall@k and mean reciprocal rank for keyword and semantic modes. Keyword recall scores about 0.33 recall@3 on that set. Vectors add about 3 KB per entry to the memory file.
- Enforced wings stop tool callers without a token. With `GM_INTEGRITY_KEY`, file edits are detected. Wing limits shape what agents recall in play; they do not hide files.
- Deleting a palace file loses its memories and its wing limits. Wings created afterwards start open.
- The reasoning backend (`docs/DIRECTOR_BRAIN.md`) records observations and decisions and recalls before each decision. Other callers use the tools directly.

## Checkpoints
The `files` checkpoint provider snapshots `content/agents/` and `content/director_memory/`. A restore rolls memories back with the world. Details in `CHECKPOINTS.md`.
