/* Trendy — Daily Quiz ("Trendy Daily"): a Wordle-style daily slang check (no network, no DOM).
 *
 * Everyone gets the same puzzle on the same local calendar date, offline:
 *   number     = days since 2026-01-01 + 1                 (2026-01-01 is Trendy Daily #1)
 *   question 1 = today's Word of the Day (TrendyWOTD.wordForDate, overrides included)
 *   questions 2–5 = four other words from the same curated, 13+-safe Word of the Day pool,
 *                picked with a date-seeded mulberry32 shuffle (salted so it never mirrors WOTD)
 *   choices    = the right answer + 3 real distractors from that pool (same "world" preferred),
 *                never duplicating the answer, shuffled with the same seeded stream
 * Questions are either "what does X mean?" (pick the meaning) or "which word means …?"
 * (pick the word; the word is masked out of the clue so it isn't a giveaway).
 *
 * The pool is only read: WOTD order and the golden fixtures are untouched.
 * Progress + streaks live in localStorage under trendy.daily.v1, keyed by date, and each
 * answer locks as soon as it is picked, so a day can't be replayed for a better score.
 * Spec: docs/daily-quiz.md
 */
(function (global) {
  "use strict";

  const STORAGE_KEY = "trendy.daily.v1";
  const QUESTIONS = 5;
  const CHOICES = 4;
  const QUIZ_SALT = 0x7d41c0de;
  const GOLDEN = 0x9e3779b1;
  const EMOJI_RIGHT = "\u{1F7E9}"; // green square
  const EMOJI_WRONG = "\u{1F7E5}"; // red square
  const FIRE = "\u{1F525}";

  const W = () => global.TrendyWOTD;

  function str(v) {
    return typeof v === "string" ? v : "";
  }

  function termsOf(entry) {
    const t = entry && entry.terms;
    if (typeof t === "string") return t.trim() ? [t] : [];
    return Array.isArray(t) ? t.filter((x) => typeof x === "string" && x.trim()) : [];
  }

  function worldsOf(entry) {
    return Array.isArray(entry && entry.worlds) ? entry.worlds.filter((w) => typeof w === "string") : [];
  }

  /** mulberry32 → uint32 stream (same generator Word of the Day uses, different seed). */
  function rng(seed) {
    let a = seed >>> 0;
    return function next() {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1) >>> 0;
      t = (t ^ ((t + Math.imul(t ^ (t >>> 7), t | 61)) >>> 0)) >>> 0;
      return (t ^ (t >>> 14)) >>> 0;
    };
  }

  function quizSeed(days) {
    return (QUIZ_SALT ^ Math.imul((days | 0) + 1, GOLDEN)) >>> 0;
  }

  /** Fisher–Yates over a copy of list using next(). */
  function shuffle(list, next) {
    const a = list.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = next() % (i + 1);
      const tmp = a[i];
      a[i] = a[j];
      a[j] = tmp;
    }
    return a;
  }

  function puzzleNumber(dateStr) {
    return W().daysSinceEpoch(dateStr) + 1;
  }

  function normalizeText(s) {
    return str(s).toLowerCase().replace(/[\u2018\u2019\u201c\u201d"']/g, "").replace(/\s+/g, " ").trim();
  }

  function escapeRe(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  /** Terms long enough to be a real giveaway ("w" or "fr" inside a clue isn't). */
  function giveawayTerms(entry) {
    return termsOf(entry)
      .map((t) => t.trim())
      .filter((t) => t.replace(/[^a-z0-9]/gi, "").length >= 3 && !t.includes("___"));
  }

  function mentions(text, entry) {
    const hay = " " + normalizeText(text) + " ";
    return giveawayTerms(entry).some((t) => {
      const needle = normalizeText(t);
      return new RegExp("(^|[^a-z0-9])" + escapeRe(needle) + "($|[^a-z0-9])").test(hay);
    });
  }

  /** Clue for "which word means …?": the entry's own words become ___. */
  function maskClue(text, entry) {
    let out = str(text);
    const terms = giveawayTerms(entry).sort((a, b) => b.length - a.length);
    for (const t of terms) {
      out = out.replace(new RegExp("(^|[^A-Za-z0-9])" + escapeRe(t) + "(?=$|[^A-Za-z0-9])", "gi"), "$1___");
    }
    return out;
  }

  function displayWord(entry) {
    return W().displayTerm(termsOf(entry)[0]);
  }

  /** Short, readable "why" for the feedback panel. */
  function blurb(entry) {
    const explain = str(entry.explain).replace(/\s+/g, " ").trim();
    const text = explain || str(entry.short).trim();
    if (text.length <= 220) return text;
    const cut = text.slice(0, 220);
    const stop = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("! "), cut.lastIndexOf("? "));
    return stop > 80 ? cut.slice(0, stop + 1) : cut.slice(0, 219).trimEnd() + "\u2026";
  }

  const STOP = new Set("about after again also been before being could does doing down from have into just like more most much only other over really same some something such than that their them then there these they thing this those very what when where which while with would your you're youre".split(" "));

  /** Content words of a meaning (4+ letters, light plural/ing stemming). */
  function contentWords(text) {
    const out = new Set();
    for (const raw of normalizeText(text).split(/[^a-z0-9]+/)) {
      if (raw.length < 4 || STOP.has(raw)) continue;
      out.add(raw.replace(/(ing|ed|es|s)$/, ""));
    }
    return out;
  }

  /** Two meanings that share a content word ("serious", "flirt") are too close to be fair choices. */
  function tooClose(a, b) {
    const A = contentWords(a);
    for (const w of contentWords(b)) if (A.has(w)) return true;
    return false;
  }

  /** Three distractor entries for answer, preferring entries that share a world. */
  function pickDistractors(pool, answer, type, next) {
    const answerKey = normalizeText(answer.short);
    const answerWord = normalizeText(displayWord(answer));
    const clue = type === "word" ? maskClue(answer.short, answer) : "";
    const ok = pool.filter((e) => {
      if (e === answer) return false;
      if (normalizeText(e.short) === answerKey) return false;
      if (normalizeText(displayWord(e)) === answerWord) return false;
      if (tooClose(e.short, answer.short)) return false;
      if (type === "meaning") {
        // A wrong meaning that names the asked word (or the right meaning naming this word) confuses.
        if (mentions(e.short, answer) || mentions(answer.short, e)) return false;
      } else if (mentions(clue, e)) {
        return false;
      }
      return true;
    });
    const worlds = new Set(worldsOf(answer));
    const mixed = shuffle(ok, next);
    const near = mixed.filter((e) => worldsOf(e).some((w) => worlds.has(w)));
    const far = mixed.filter((e) => !worldsOf(e).some((w) => worlds.has(w)));
    const out = [];
    const seen = new Set([type === "word" ? answerWord : answerKey]);
    for (const e of near.concat(far)) {
      const k = type === "word" ? normalizeText(displayWord(e)) : normalizeText(e.short);
      if (seen.has(k)) continue;
      seen.add(k);
      out.push(e);
      if (out.length === CHOICES - 1) break;
    }
    return out;
  }

  /** A "which word means" clue that still spells the word ("Outfit check" → fit check) is a giveaway. */
  function clueGivesAway(entry) {
    const clue = normalizeText(maskClue(str(entry.short), entry)).replace(/[^a-z0-9]/g, "");
    return giveawayTerms(entry).some((t) => {
      const k = normalizeText(t).replace(/[^a-z0-9]/g, "");
      return k.length >= 3 && clue.includes(k);
    });
  }

  function makeQuestion(pool, entry, wanted, next, featured) {
    const type = wanted === "word" && clueGivesAway(entry) ? "meaning" : wanted;
    const distractors = pickDistractors(pool, entry, type, next);
    const all = shuffle([entry].concat(distractors), next);
    const label = (e) => (type === "word" ? displayWord(e) : str(e.short).trim());
    return {
      type,
      featured: !!featured,
      term: displayWord(entry),
      prompt: type === "word" ? "Which word means\u2026" : "What does this mean?",
      clue: type === "word" ? maskClue(str(entry.short).trim(), entry) : displayWord(entry),
      choices: all.map(label),
      answer: all.indexOf(entry),
      meaning: str(entry.short).trim(),
      explain: blurb(entry),
    };
  }

  /**
   * The quiz for dateStr. options: { overrides, pool } like TrendyWOTD.wordForDate.
   * Returns { date, number, wordOfTheDay, questions: [{ type, featured, term, prompt, clue,
   * choices, answer, meaning, explain }] } or null when the pool is too small.
   */
  function quizForDate(slang, dateStr, options) {
    const opts = options || {};
    const T = W();
    const pool = opts.pool || T.buildPool(slang);
    if (pool.length < QUESTIONS + CHOICES) return null;
    const date = dateStr || T.localDateString();
    const days = T.daysSinceEpoch(date);
    const word = T.wordForDate(slang, date, { pool, overrides: opts.overrides });
    const featured = word.entry;
    const next = rng(quizSeed(days));
    const others = shuffle(pool.filter((e) => e !== featured), next).slice(0, QUESTIONS - 1);
    const types = shuffle(["meaning", "word", "meaning", "word"], next);
    const questions = [makeQuestion(pool, featured, "meaning", next, true)];
    others.forEach((e, i) => questions.push(makeQuestion(pool, e, types[i % types.length], next, false)));
    return { date, number: days + 1, wordOfTheDay: word.term, questions };
  }

  // ---- progress + streaks (pure helpers; storage is optional) ----

  function emptyStore() {
    return { v: 1, days: {} };
  }

  function normalizeStore(raw) {
    const out = emptyStore();
    const days = raw && typeof raw === "object" && raw.days && typeof raw.days === "object" ? raw.days : {};
    for (const date of Object.keys(days)) {
      const d = days[date];
      if (!W().isValidDate(date) || !d || typeof d !== "object") continue;
      const total = Number.isInteger(d.total) && d.total > 0 ? d.total : QUESTIONS;
      const results = Array.isArray(d.results) ? d.results.slice(0, total).map((x) => x === true) : [];
      const picks = Array.isArray(d.picks) ? d.picks.slice(0, results.length).map((x) => (Number.isInteger(x) ? x : -1)) : [];
      while (picks.length < results.length) picks.push(-1);
      out.days[date] = {
        number: Number.isInteger(d.number) ? d.number : puzzleNumber(date),
        picks,
        results,
        total,
        done: results.length >= total,
      };
    }
    return out;
  }

  function dayOf(store, date) {
    return (store && store.days && store.days[date]) || null;
  }

  /**
   * Lock in an answer. Only the next unanswered question counts; re-answering or skipping ahead
   * is ignored (no replays for a higher score). Returns a new store.
   */
  function recordAnswer(store, quiz, qIndex, pick) {
    const next = normalizeStore(store);
    const date = quiz.date;
    const day = next.days[date] || { number: quiz.number, picks: [], results: [], total: quiz.questions.length, done: false };
    if (day.done || qIndex !== day.results.length || !quiz.questions[qIndex]) return next;
    day.picks = day.picks.concat([pick]);
    day.results = day.results.concat([pick === quiz.questions[qIndex].answer]);
    day.done = day.results.length >= day.total;
    next.days[date] = day;
    return next;
  }

  function doneDates(store) {
    const days = (store && store.days) || {};
    return Object.keys(days)
      .filter((d) => days[d] && days[d].done)
      .sort();
  }

  /** Consecutive completed days ending today (or yesterday, if today isn't finished yet). */
  function currentStreak(store, today) {
    const T = W();
    const done = new Set(doneDates(store));
    let day = done.has(today) ? today : T.addDays(today, -1);
    let n = 0;
    while (done.has(day)) {
      n++;
      day = T.addDays(day, -1);
    }
    return n;
  }

  function bestStreak(store) {
    const T = W();
    let best = 0;
    let run = 0;
    let prev = null;
    for (const d of doneDates(store)) {
      run = prev && T.addDays(prev, 1) === d ? run + 1 : 1;
      if (run > best) best = run;
      prev = d;
    }
    return best;
  }

  function stats(store, today) {
    const dates = doneDates(store);
    let correct = 0;
    let answered = 0;
    let perfect = 0;
    for (const d of dates) {
      const r = store.days[d].results;
      const c = r.filter(Boolean).length;
      correct += c;
      answered += r.length;
      if (c === r.length) perfect++;
    }
    return {
      played: dates.length,
      correct,
      answered,
      perfect,
      accuracy: answered ? Math.round((correct / answered) * 100) : 0,
      currentStreak: currentStreak(store, today),
      bestStreak: bestStreak(store),
    };
  }

  function grid(results) {
    return (Array.isArray(results) ? results : []).map((ok) => (ok ? EMOJI_RIGHT : EMOJI_WRONG)).join("");
  }

  /**
   * Trendy Daily #351 · 4/5
   * (grid of green/red squares)
   * (fire) 3-day streak
   * https://bluenightlightpup.github.io/trendy/app/
   */
  function shareText(result, url) {
    const results = (result && result.results) || [];
    const total = (result && result.total) || results.length;
    const score = results.filter(Boolean).length;
    const lines = ["Trendy Daily #" + result.number + " \u00b7 " + score + "/" + total, grid(results)];
    const streak = (result && result.streak) | 0;
    if (streak > 0) lines.push(FIRE + " " + streak + "-day streak");
    lines.push(url || (W() && W().APP_URL) || "https://bluenightlightpup.github.io/trendy/app/");
    return lines.join("\n");
  }

  function storageOf(storage) {
    return storage || (typeof global.localStorage !== "undefined" ? global.localStorage : null);
  }

  function loadStore(storage) {
    const s = storageOf(storage);
    if (!s) return emptyStore();
    try {
      return normalizeStore(JSON.parse(s.getItem(STORAGE_KEY) || "null"));
    } catch {
      return emptyStore();
    }
  }

  function saveStore(store, storage) {
    const s = storageOf(storage);
    const next = normalizeStore(store);
    if (s) {
      try {
        s.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        /* storage full or blocked: keep in memory */
      }
    }
    return next;
  }

  global.TrendyQuiz = {
    STORAGE_KEY,
    QUESTIONS,
    CHOICES,
    quizSeed,
    puzzleNumber,
    maskClue,
    quizForDate,
    emptyStore,
    normalizeStore,
    dayOf,
    recordAnswer,
    currentStreak,
    bestStreak,
    stats,
    grid,
    shareText,
    loadStore,
    saveStore,
  };
})(typeof window !== "undefined" ? window : globalThis);
