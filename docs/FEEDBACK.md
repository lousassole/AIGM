# Player feedback to the GM

Players talk to the GM and the World Director out of character: bug reports, issues, questions, requests, and ideas.

## Sending
- In chat (T): `/bug`, `/issue`, `/ask` (or `/gm`), `/request`, `/idea`, then the message. No NPC hears it.
- In code: `GMFeedback.submit(kind, text)`.
- Each message is written to `content/feedback/inbox/` with context: build version, scene, profile, player position, the last 20 event names, and the latest checkpoint id, so the GM can reproduce a bug.
- The World Director also sees each message as a `player.feedback` event (importance 3) and may respond in its own voice.

## Answering
| Tool | Use |
| --- | --- |
| `feedback_list(status, kind)` | Newest first, with counts by status. Files new messages first. |
| `feedback_get(id)` | Full message with context and history. |
| `feedback_reply(id, text)` | GM only. The reply appears in game as an announcement ("GM: ..."). |
| `feedback_update(id, status, note)` | GM only. open, acknowledged, answered, resolved, wont_fix. |

## Rules
- Feedback lives outside checkpoints. Restoring a save never erases a report or a reply.
- Messages are capped at 2000 characters, replies at 280. Invalid files move to `inbox/rejected/`.
- Replies are delivered when the game polls, every 2 seconds.
