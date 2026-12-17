import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { runInThisContext } from "node:vm";

const __dirname = dirname(fileURLToPath(import.meta.url));
runInThisContext(readFileSync(join(__dirname, "../wotd.js"), "utf8"), { filename: "wotd.js" });
runInThisContext(readFileSync(join(__dirname, "../quiz.js"), "utf8"), { filename: "quiz.js" });
const W = globalThis.TrendyWOTD;
const Q = globalThis.TrendyQuiz;
const J = (p) => JSON.parse(readFileSync(join(__dirname, p), "utf8"));
const slang = J("../data/slang.json");
const overrides = J("../data/word-of-the-day.json");
const golden = J("../../Tests/Fixtures/wotd-golden.json");
const pool = W.buildPool(slang);
const norm = (s) => String(s).toLowerCase().replace(/\s+/g, " ").trim();

/** A tiny in-memory localStorage. */
function memStorage() {
  const m = new Map();
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
}

/** Finish a day's quiz with the given right/wrong pattern. */
function play(store, date, pattern) {
  const quiz = Q.quizForDate(slang, date, { pool, overrides });
  pattern.forEach((right, i) => {
    const q = quiz.questions[i];
    const pick = right ? q.answer : (q.answer + 1) % q.choices.length;
    store = Q.recordAnswer(store, quiz, i, pick);
  });
  return store;
}

test("quiz is deterministic for a date (same 5 questions, choices, answers)", () => {
  const a = Q.quizForDate(slang, "2026-12-17", { pool, overrides });
  const b = Q.quizForDate(JSON.parse(JSON.stringify(slang)), "2026-12-17", { overrides });
  assert.deepEqual(a, b);
  assert.equal(a.questions.length, 5);
  assert.equal(a.number, 351);
  const c = Q.quizForDate(slang, "2026-12-18", { pool, overrides });
  assert.notDeepEqual(a.questions.map((q) => q.term), c.questions.map((q) => q.term));
});

test("puzzle number counts from the Word of the Day epoch", () => {
  assert.equal(Q.puzzleNumber("2026-01-01"), 1);
  assert.equal(Q.puzzleNumber("2026-01-11"), 11);
  assert.equal(Q.quizForDate(slang, "2027-01-01", { pool }).number, 366);
});

test("question 1 is the Word of the Day (golden vectors and overrides)", () => {
  for (const v of golden.vectors) {
    const quiz = Q.quizForDate(slang, v.date, { pool, overrides: {} });
    assert.equal(quiz.questions[0].term, v.term, v.date);
    assert.equal(quiz.questions[0].featured, true);
    assert.equal(quiz.questions[0].type, "meaning");
    assert.equal(quiz.wordOfTheDay, v.term);
  }
  const forced = Q.quizForDate(slang, "2026-12-17", { pool, overrides: { "2026-12-17": "rizz" } });
  assert.equal(forced.questions[0].term, W.wordForDate(slang, "2026-12-17", { pool, overrides: { "2026-12-17": "rizz" } }).term);
});

test("a year of quizzes: unique words, 4 distinct choices, exactly one right answer", () => {
  const poolShorts = new Set(pool.map((e) => e.short.trim()));
  const poolWords = new Set(pool.map((e) => W.displayTerm(e.terms[0])));
  const positions = [0, 0, 0, 0];
  for (let i = 0; i < 400; i++) {
    const date = W.addDays("2026-06-01", i);
    const quiz = Q.quizForDate(slang, date, { pool, overrides });
    const terms = quiz.questions.map((q) => norm(q.term));
    assert.equal(new Set(terms).size, 5, date + " repeats a word");
    for (const q of quiz.questions) {
      assert.equal(q.choices.length, 4, date);
      assert.equal(new Set(q.choices.map(norm)).size, 4, date + " duplicate choice");
      assert.ok(q.answer >= 0 && q.answer < 4);
      positions[q.answer]++;
      if (q.type === "meaning") {
        assert.equal(q.choices[q.answer], q.meaning);
        for (const c of q.choices) assert.ok(poolShorts.has(c), "choice is a real definition: " + c);
      } else {
        assert.equal(q.choices[q.answer], q.term);
        for (const c of q.choices) assert.ok(poolWords.has(c), "choice is a real word: " + c);
        assert.ok(!norm(q.clue).includes(norm(q.term)) || norm(q.term).replace(/[^a-z0-9]/g, "").length < 3, date + " clue gives away " + q.term);
      }
    }
  }
  // Right answer lands in every slot, roughly evenly.
  for (const n of positions) assert.ok(n > 300, "answer position skew: " + positions);
});

test("quiz only reads the Word of the Day pool (golden pool unchanged)", () => {
  Q.quizForDate(slang, "2026-12-17", { pool, overrides });
  assert.equal(W.buildPool(slang).length, golden.poolSize);
  assert.deepEqual(W.buildPool(slang).map((e) => e.terms[0]), golden.pool);
});

test("maskClue hides the word inside its own definition", () => {
  assert.equal(Q.maskClue("tea = gossip; spill the tea", { terms: ["tea", "spill the tea"] }), "___ = gossip; ___");
  assert.equal(Q.maskClue("Steady and calm", { terms: ["tea"] }), "Steady and calm");
});

test("answers lock: no replays, no skipping ahead, done after 5", () => {
  const quiz = Q.quizForDate(slang, "2026-12-17", { pool, overrides });
  let s = Q.emptyStore();
  s = Q.recordAnswer(s, quiz, 1, 0); // skipping ahead is ignored
  assert.equal(Q.dayOf(s, "2026-12-17"), null);
  s = Q.recordAnswer(s, quiz, 0, (quiz.questions[0].answer + 1) % 4); // wrong
  s = Q.recordAnswer(s, quiz, 0, quiz.questions[0].answer); // re-answer ignored
  assert.deepEqual(Q.dayOf(s, "2026-12-17").results, [false]);
  for (let i = 1; i < 5; i++) s = Q.recordAnswer(s, quiz, i, quiz.questions[i].answer);
  const day = Q.dayOf(s, "2026-12-17");
  assert.equal(day.done, true);
  assert.deepEqual(day.results, [false, true, true, true, true]);
  assert.equal(day.number, 351);
  const again = Q.recordAnswer(s, quiz, 5, 0);
  assert.deepEqual(Q.dayOf(again, "2026-12-17").results, day.results);
});

test("streaks: consecutive days, yesterday keeps it alive, a missed day resets", () => {
  let s = Q.emptyStore();
  for (const d of ["2026-12-10", "2026-12-11", "2026-12-12"]) s = play(s, d, [true, true, true, true, true]);
  for (const d of ["2026-12-14", "2026-12-15"]) s = play(s, d, [true, false, true, false, true]);
  assert.equal(Q.currentStreak(s, "2026-12-15"), 2);
  assert.equal(Q.currentStreak(s, "2026-12-16"), 2, "today not played yet: yesterday's streak still counts");
  assert.equal(Q.currentStreak(s, "2026-12-17"), 0, "missed a whole day: streak resets");
  assert.equal(Q.bestStreak(s), 3);
  // An unfinished day doesn't count toward a streak.
  const quiz = Q.quizForDate(slang, "2026-12-16", { pool, overrides });
  const partial = Q.recordAnswer(s, quiz, 0, quiz.questions[0].answer);
  assert.equal(Q.currentStreak(partial, "2026-12-16"), 2);
  const full = play(s, "2026-12-16", [true, true, true, true, true]);
  assert.equal(Q.currentStreak(full, "2026-12-16"), 3);
  assert.equal(Q.bestStreak(full), 3);
  const st = Q.stats(full, "2026-12-17");
  assert.equal(st.played, 6);
  assert.equal(st.correct, 3 * 5 + 2 * 3 + 5);
  assert.equal(st.answered, 30);
  assert.equal(st.accuracy, Math.round((26 / 30) * 100));
  assert.equal(st.perfect, 4);
  assert.equal(st.currentStreak, 3);
  // Streak across a month/year boundary.
  let y = Q.emptyStore();
  for (const d of ["2026-12-30", "2026-12-31", "2027-01-01"]) y = play(y, d, [true, true, true, true, true]);
  assert.equal(Q.currentStreak(y, "2027-01-01"), 3);
  assert.equal(Q.bestStreak(y), 3);
});

test("share text is the compact Wordle-style block", () => {
  const text = Q.shareText({ number: 11, results: [true, true, true, false, true], total: 5, streak: 3 });
  assert.equal(
    text,
    "Trendy Daily #11 \u00b7 4/5\n\u{1F7E9}\u{1F7E9}\u{1F7E9}\u{1F7E5}\u{1F7E9}\n\u{1F525} 3-day streak\nhttps://bluenightlightpup.github.io/trendy/app/"
  );
  const noStreak = Q.shareText({ number: 1, results: [false, false, false, false, false], total: 5, streak: 0 });
  assert.equal(noStreak.split("\n").length, 3);
  assert.ok(noStreak.startsWith("Trendy Daily #1 \u00b7 0/5\n"));
  assert.ok(!noStreak.includes("streak"));
  assert.equal(Q.grid([true, false]), "\u{1F7E9}\u{1F7E5}");
});

test("storage round-trips and survives junk", () => {
  const store = memStorage();
  let s = play(Q.emptyStore(), "2026-12-17", [true, true, false, true, true]);
  Q.saveStore(s, store);
  const back = Q.loadStore(store);
  assert.deepEqual(back, Q.normalizeStore(s));
  assert.equal(Q.stats(back, "2026-12-17").currentStreak, 1);
  store.setItem(Q.STORAGE_KEY, "{not json");
  assert.deepEqual(Q.loadStore(store), Q.emptyStore());
  store.setItem(Q.STORAGE_KEY, JSON.stringify({ days: { nope: { results: [true] }, "2026-12-01": { results: [true, "x", true, true, true, true, true] } } }));
  const cleaned = Q.loadStore(store);
  assert.deepEqual(Object.keys(cleaned.days), ["2026-12-01"]);
  assert.deepEqual(cleaned.days["2026-12-01"].results, [true, false, true, true, true]);
  assert.equal(cleaned.days["2026-12-01"].done, true);
});
