# Trendy Daily (daily slang quiz + streaks)

A Wordle-style daily hook: five quick multiple-choice questions, the same for everyone on a given **local calendar date**, offline, no server, no accounts. Question 1 is always today's [word of the day](word-of-the-day.md). Finish it, then share a compact emoji result to the group chat.

| Where | What |
|-------|------|
| Home | "Trendy Daily #N" card under the word of the day: status, 🔥 streak badge, progress squares, Play / Continue / See your result, and Share result once done |
| Quiz screen | One question at a time → instant right/wrong highlight plus the word's meaning and a short explanation → Next. Result screen: score, emoji grid, Share result, stats, review of all five words (tap one to decode it) |
| You | "Trendy Daily" card: Played, Accuracy, Streak, Best, and a button to play or see today's result |
| Deep link | `app/?daily` opens today's quiz (the website's word-of-the-day section links here) |

Implementation: [`web/quiz.js`](../web/quiz.js) (pure logic, global `TrendyQuiz`), UI in [`web/app.js`](../web/app.js) and [`web/styles.css`](../web/styles.css), tests in [`web/tests/quiz.test.mjs`](../web/tests/quiz.test.mjs).

## Puzzle

1. **Number.** `days since 2026-01-01 + 1`, the same epoch as word of the day, so 2026-01-01 is Trendy Daily #1 and 2026-12-17 is #351.
2. **Pool.** The exact word-of-the-day pool (`TrendyWOTD.buildPool`): curated meaning + origin, no Abbreve or Radar rows, 13+ safe. The quiz only reads it. It never changes the pool, the word order or `Tests/Fixtures/wotd-golden.json`, and new lexicon entries keep `wotd: false` as before.
3. **Question 1.** Today's word (`wordForDate`, overrides included), as "What does this mean?".
4. **Questions 2–5.** A mulberry32 stream seeded with `0x7D41C0DE XOR imul(days + 1, 0x9E3779B1)` shuffles the rest of the pool and takes four words. Two are "What does this mean?" and two are "Which word means…" (order shuffled). In a "which word" clue the word's own terms are replaced with `___`. If the clue would still spell the word (for example "Outfit check" for *fit check*), the question falls back to "what does this mean".
5. **Choices.** The right answer plus three real distractors from the pool, picked from the same seeded stream. Words that share a "world" (TikTok, Gaming…) are preferred, so wrong answers are plausible. A distractor is skipped if it duplicates the answer, shares a content word with the right meaning (no two near-synonyms), names the asked word, or appears in the clue. The four choices are shuffled, and the right answer lands evenly in A–D.

## Progress, streaks and share text

- Stored in `localStorage["trendy.daily.v1"]` as `{ v: 1, days: { "YYYY-MM-DD": { number, picks, results, total, done } } }`.
- Each answer locks the moment it's picked. Re-answering and skipping ahead are ignored, so you can't replay a day for a better score, but you can always reopen the result and share it.
- **Current streak:** consecutive completed days ending today, or ending yesterday if today isn't finished yet (the streak stays alive until midnight). A missed day resets it. **Best streak:** the longest run ever. **Played / Accuracy:** completed days and right answers ÷ answered.
- Share text uses `navigator.share` on phones. Otherwise it's copied to the clipboard and the button says **Copied!**

```
Trendy Daily #351 · 4/5
🟩🟩🟥🟩🟩
🔥 3-day streak
https://bluenightlightpup.github.io/trendy/app/
```

The streak line is left out when the streak is 0.
