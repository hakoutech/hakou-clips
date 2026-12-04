# How to pick the best moments

You are the editor. The scripts do the mechanical work; **this judgment is the product**.
Read the whole transcript once before choosing anything.

## What a good short is
A good short is **one self-contained idea** that a stranger can understand with zero context.
It **opens on a hook**, every line after it continues that story, and it **ends on a payoff**.

- **Length:** 25–60 s of speech is the sweet spot (hard limits 15–90 s). Shorter is better than padded.
- **The hook lands in the first 1–3 seconds**, so start on the hook line itself, never on a warm-up
  ("So, um, yeah, the thing is…").
- **One idea per short.** If a moment needs two ideas, it's two shorts or neither.

## Hook types (the first line must be one of these)
1. **Contrarian or negative claim**: "Most advice about X is wrong." / "Stop doing X."
2. **A question the viewer already asks themselves**: "Why do some people get rich and others don't?"
3. **A surprising fact or number**: a concrete figure, an unexpected result.
4. **A story opener**: "When I was 23, I had $1,000 to my name…"
5. **Desire + obstacle**: "If you want X, the thing stopping you is Y."
6. **Relatable situation + reframe**: something everyone does, seen in a new way.

A hook does two jobs: it **opens a curiosity gap** ("I need to hear the answer"), and it **signals
relevance** ("this is for me"). When several hooks compete, pick the one with the widest curiosity
gap whose **payoff exists inside the same clip**. A hook you can't resolve within the clip is the wrong hook.

## Story shape (flexible)
hook → contrast or stakes ("but…") → explanation, proof or story → escalation → **payoff**
(the lesson, the answer or the outcome). The last line must feel like an ending: a conclusion, a
punchline, a rule or a call to action. Never end mid-thought, on "and…", or on a setup.

**Ending traps** (both happened in testing):
- **A line break is not a sentence end.** Transcript lines can break inside a long sentence, so
  check that your last word really finishes the sentence (`run.py find` shows what follows).
- **Don't end on a filler restatement.** If the strongest line is followed by a weaker "so it's
  really that…" line that leads into the next thought, end on the strong line. The last thing the
  viewer hears should be the punchline, not a bridge.

## What to leave out
- Warm-ups, "as I said earlier", references to things outside the clip ("like the guy I mentioned").
- Ads, sponsor reads, "like and subscribe", housekeeping, inside jokes, cross-talk.
- Tangents, even good ones. Jump to the line that sums up the lesson.
- Retakes and false starts. With repeated takes, use the best (usually the last) complete one.

## Continuous first, splice only when it clearly wins
- **Default: one continuous range.** It always sounds natural.
- You may join **2–3 ranges** from the same video only when it clearly makes a better short. The
  usual case is a strong hook line from later in the video placed first, followed by the
  explanation. Each joined piece must be whole sentences, and together they must read naturally.
  Never build a sentence the speaker didn't say.
- Ranges of different clips must not overlap.

## How many
Usually **3–8 clips** per video (about one per 4–8 minutes of strong content). Quality over count:
3 great clips beat 8 average ones. If nothing is clip-worthy, say so.

## Ranking (score 1–10)
Rank by: hook strength (curiosity + relevance) > a clear payoff > emotional energy (conviction,
humour, surprise) > quotability (a line someone would screenshot) > visual clarity (the speaker
on camera, not a slide). Put the best clip first.

## Timestamps
- Use the `[start-end]` seconds from `transcript.txt`. Start at the **start** of the hook line and
  end at the **end** of the payoff line.
- Times don't need to be perfect: the cutter snaps them to whole words and adds natural handles.
  Never cut inside a sentence, though.

## clips.json format
Write `output/<project>/clips.json`:

```json
{
  "clips": [
    {
      "id": 1,
      "title": "Why Working Harder Won't Make You Rich",
      "label": "Hard work isn't enough",
      "hook": "Exact first line of the clip",
      "ranges": [[123.4, 171.9]],
      "score": 9,
      "hook_type": "contrarian",
      "why": "One sentence: why this works as a standalone short",
      "emphasis": ["broke", "ten", "million"],
      "description": "1-3 sentences for the description box. No hashtags here.",
      "hashtags": ["money", "wealth", "careeradvice", "shorts"]
    }
  ]
}
```

- `title`, `description` and `hashtags` are published as they are (YouTube, Instagram, Facebook,
  TikTok), possibly by an automation with nobody proofreading. See "Title, description and hashtags".
- `emphasis`: 2–6 single words that carry the meaning (numbers, money, strong verbs, the key
  noun). They stay highlighted in the brand colour in the captions. Use the exact word as spoken.
- `ranges`: one `[start, end]` pair, or 2–3 pairs for a splice (they play in the listed order).
- `cover_at` (optional): seconds into the clip for its cover frame. Leave it out; `edit` picks a
  clean frame itself. Add it only when the picked `edited/<clip>.jpg` shows a bad moment.
- `focus` (optional, gameplay with a fixed `--layout` only): zoom onto one region of the frame
  for a while, e.g. the money counter or kill feed in a game HUD the moment it matters:
  `"focus": [{"from": 130.2, "to": 133.0, "box": [1450, 40, 420, 90]}]`. `from`/`to` are
  **source** seconds (same clock as `ranges`), `box` is `[x, y, w, h]` in source pixels; find it
  with `python run.py frames <project> --at <t>`. A box that fits a 9:16 crop fills the screen;
  a wide one is shown full width over a blurred background. Keep each window short (2–4 s) and
  leave it out unless the user asks or the clip only makes sense when the region is readable.

## Title, description and hashtags
These are the public text of the post. Write them for a stranger scrolling a feed who has never
heard of the video.

**Title** (the YouTube title, and the first line people see elsewhere)
- 40–60 characters, never over 70: longer titles get cut off in the feed.
- Say what the clip is about in plain words, and name the person, game or topic people search
  for. "Marathon Runner Explains Why She Never Stretches" beats "The No-Stretch Rule".
- Open a curiosity gap the clip really closes. Promise nothing the clip doesn't deliver.
- A label is not a title. "The Kitchen Incident" means nothing to a stranger; "The Chef Who
  Burned a Wedding Cake an Hour Before the Party" does.
- Title Case or sentence case. No ALL CAPS, no hashtags, no emoji, no swearing, no quote marks
  around the whole title. Every clip of a video gets a clearly different title.

**Label** (the on-screen banner between facecam and game in split layout)
- 2–6 words, at most 30 characters, so it stays big and readable on a phone.
- A punchy version of the title, in the viewer's words: "Beating the final boss on 1 HP",
  "Chef burns the wedding cake". Sentence case; one word in capitals for emphasis is fine.
- No emoji (the font can't draw them; they are dropped), no hashtags, no swearing.
- Always write it, even for talking-head videos: `edit --banner on` can show it on any clip.

**Description** (1–3 short sentences)
- The first sentence adds something the title didn't: the stakes, the context, or who is speaking.
- Then, when it fits, one line that invites a reaction (a question to answer in the comments).
- Credit the source when it is someone else's video: "From <show or channel name>."
- Plain text. No hashtags (they go in `hashtags`), no links, no "like and subscribe".
- At most one emoji, and only if it suits the creator's tone.

**Hashtags** (4–6, written without the `#`)
- Mix: 1–2 specific (the person, show or game: `marathon`, `minecraft`), 2–3 topic (`running`,
  `gamingclips`), 1 broad (`shorts`, `sports`).
- One word each, lowercase, no spaces or punctuation. Only tags that truly describe the clip.

## Quality checklist (run it before you write the file)
- [ ] Would the title make sense, and make someone curious, with no context at all?
- [ ] Does every clip have a description and 4–6 hashtags?
- [ ] Would a stranger understand it with zero context?
- [ ] Is the first line a real hook, with no warm-up?
- [ ] Does it end on a payoff, not mid-thought?
- [ ] Is it 15–90 s (ideally 25–60 s)?
- [ ] One idea only, with nothing that refers outside the clip?
- [ ] No ads, housekeeping or retakes?
- [ ] No overlap with another clip?
