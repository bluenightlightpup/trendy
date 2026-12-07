import XCTest
@testable import Trendy

/// Decode ladder parity with web/decode-ai.js (see web/tests/decode.test.mjs).
final class DecodeTests: XCTestCase {
    func testBundledLexiconsLoad() {
        XCTAssertGreaterThan(TestData.shared.trends.count, 50)
        XCTAssertGreaterThan(TestData.shared.slang.count, 50)
        XCTAssertGreaterThan(TestData.shared.abbreve.count, 100)
    }

    func test67IsGenAlphaSlangWithOriginThenAge() {
        let ans = TestData.decode("what does 67 mean?")
        XCTAssertEqual(DecodeEngine.normalize(ans.term), "67")
        XCTAssertEqual(ans.source, .lexicon)
        XCTAssertEqual(ans.parts.first?.title, "Slang meaning")
        XCTAssertTrue(ans.parts.first?.body.localizedCaseInsensitiveContains("brainrot") ?? false)
        let titles = ans.parts.map(\.title)
        guard let origin = titles.firstIndex(of: "Where it comes from"),
              let who = titles.firstIndex(of: "Who says this") else {
            return XCTFail("67 should have origin and Who says this: \(titles)")
        }
        XCTAssertLessThan(origin, who)
        XCTAssertTrue(ans.part("Who says this")?.body.hasPrefix("Gen Alpha") ?? false)
    }

    func testNahIdWinPunctuationVariantsMatchTheSamePhrase() {
        for q in ["nah id win", "nah I'd win", "Nah, I\u{2019}d win!", "NAH I\u{2019}D WIN"] {
            let ans = TestData.decode(q)
            XCTAssertEqual(ans.source, .lexicon, q)
            XCTAssertEqual(ans.parts.first?.title, "Slang meaning", q)
            XCTAssertTrue(ans.parts.first?.body.contains("I\u{2019}d still win") ?? false, q)
            XCTAssertNil(ans.part("Other senses"), q)
            XCTAssertTrue(ans.part("Who says this")?.body.hasPrefix("Gen Z") ?? false, q)
            XCTAssertEqual(TestData.engine.dictionaryLookupWord(for: q), "", "phrases never hit the dictionary: \(q)")
        }
        XCTAssertEqual(DecodeEngine.normalize("Nah, I\u{2019}d win!"), "nah id win")
    }

    func testAlphaSlangSenseLeadsEvenWithDictionarySenses() {
        let greek = DictionaryResult(
            word: "alpha",
            defs: [DictionaryDefinition(part: "noun", text: "The first letter of the Greek alphabet.")],
            provider: "dictionaryapi"
        )
        let ans = TestData.decode("alpha", dictionary: greek)
        XCTAssertEqual(ans.parts.first?.title, "Slang meaning")
        XCTAssertTrue(ans.parts.first?.body.contains("TikTok/internet slang") ?? false)
        XCTAssertTrue(ans.part("Who says this")?.body.hasPrefix("Gen Z") ?? false)
        XCTAssertTrue(ans.part("Other senses")?.body.contains("Greek alphabet") ?? false)
        XCTAssertEqual(ans.sourceLabel, "Trendy lexicon + dictionary")
    }

    func testNaLeadsWithNahAndListsTheAbbreviation() {
        let ans = TestData.decode("na")
        XCTAssertEqual(ans.source, .lexicon)
        XCTAssertEqual(ans.parts.first?.title, "Slang meaning")
        XCTAssertNotNil(ans.parts.first?.body.range(of: "\\bno\\b", options: [.regularExpression, .caseInsensitive]))
        XCTAssertTrue(ans.part("Also short for")?.body.contains("Not Applicable") ?? false)
        XCTAssertTrue(ans.part("Who says this")?.body.hasPrefix("Mixed") ?? false)
    }

    func testWOnlyMatchesTheWholeQuery() {
        for q in ["W", "w"] {
            let ans = TestData.decode(q)
            XCTAssertEqual(ans.parts.first?.title, "Slang meaning", q)
            XCTAssertTrue(ans.parts.first?.body.localizedCaseInsensitiveContains("win") ?? false, q)
            XCTAssertNotNil(ans.part("Where it comes from"), q)
        }
        // "win" must not be hijacked by the one-letter W card.
        let win = TestData.decode("win")
        XCTAssertFalse(win.allText.contains("A win \u{2014} something good happened"))
        XCTAssertNotEqual(win.trendID.flatMap { TestData.shared.trend(id: $0)?.title }, "W")
    }

    func testAbbreviationRowsNeverHijackWordsInsideAPhrase() {
        let ans = TestData.decode("i was so tired")
        XCTAssertFalse(ans.allText.contains("Wait a Second"))
        XCTAssertFalse(ans.allText.contains("Significant Other"))
        XCTAssertEqual(ans.source, .fallback)
        XCTAssertEqual(ans.sourceLabel, "Best guess")
        XCTAssertTrue(ans.isLowerConfidence)
        XCTAssertFalse(ans.parts.isEmpty)
        // Exact queries still decode the abbreviation.
        XCTAssertTrue(TestData.decode("s/o").parts.first?.body.contains("Shout Out") ?? false)
    }

    func testUltraShortAbbrevsAreExactMatchOnly() {
        XCTAssertTrue(TestData.decode("ib").parts.first?.body.contains("Inspired By") ?? false)
        let nah = TestData.decode("nah")
        XCTAssertFalse(nah.allText.contains("Inspired By"))
        XCTAssertEqual(nah.parts.first?.title, "Slang meaning")
    }

    func testAccurateLabels() {
        XCTAssertEqual(TestData.decode("jk").parts.first?.title, "Texting abbreviation")
        XCTAssertEqual(TestData.decode("bro").parts.first?.title, "Slang meaning")
        XCTAssertEqual(TestData.decode("s/o").parts.first?.title, "Texting abbreviation")
        XCTAssertEqual(TestData.decode("ib").sourceLabel, "Abbreviation list")
    }

    func testNeverBlank() {
        for q in ["xqzzyflorb", "xqzzyflorb-99", "zzzq vvvq", "?"] {
            let ans = TestData.decode(q, newHere: true)
            XCTAssertFalse(ans.parts.isEmpty, q)
            XCTAssertFalse(ans.allText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, q)
        }
        let nonsense = TestData.decode("xqzzyflorb")
        XCTAssertEqual(nonsense.source, .fallback)
        XCTAssertTrue(nonsense.isLowerConfidence)
        XCTAssertEqual(TestData.decode("abcd").source, .heuristic)
        XCTAssertEqual(TestData.decode("abcd").sourceLabel, "Pattern guess")
    }

    func testDictionaryOnlyFallbackIsLabelledHonestly() {
        let dict = DictionaryResult(word: "florbix", defs: [DictionaryDefinition(part: "noun", text: "A made-up test word.")], provider: "dictionaryapi")
        let ans = TestData.decode("florbix", dictionary: dict)
        XCTAssertEqual(ans.source, .dictionary)
        XCTAssertEqual(ans.sourceLabel, "Dictionary")
        XCTAssertTrue(ans.isLowerConfidence)
        XCTAssertEqual(ans.parts.first?.title, "Meaning")
    }

    func testExtractTermQuestionForms() {
        XCTAssertEqual(DecodeEngine.extractTerm("what does jk mean?"), "jk")
        XCTAssertEqual(DecodeEngine.extractTerm("define skill issue"), "skill issue")
        XCTAssertEqual(DecodeEngine.extractTerm("rizz"), "rizz")
        XCTAssertEqual(DecodeEngine.extractTerm("meaning of aura"), "aura")
        XCTAssertEqual(DecodeEngine.extractTerm("what\u{2019}s rizz?"), "rizz")
        XCTAssertEqual(DecodeEngine.applyAlias("skibiti toilet"), "skibidi toilet")
    }

    func testStripHtmlRemovesStyleBlocksAndInvisibleCharacters() {
        let raw = "<style data-mw-deduplicate=\"x\">.mw-parser-output .defdate{font-size:smaller}</style>"
            + "<span>A person <b>\u{2019}s</b> charm <i>.</i> .</span> from it +\u{200E} is\u{200B}&nbsp;fun &amp; more"
        let out = TextCleaner.stripHtml(raw)
        XCTAssertFalse(out.contains("mw-parser-output"))
        XCTAssertFalse(out.contains("{"))
        XCTAssertFalse(out.contains("\u{200B}"))
        XCTAssertTrue(out.contains("person\u{2019}s charm."), out)
        XCTAssertTrue(out.contains("it + is fun & more"), out)
        XCTAssertEqual(TextCleaner.stripHtml(".mw-parser-output .defdate{font-size:smaller} Charm or appeal."), "Charm or appeal.")
    }

    func testDictionaryParserIsQuietOnMisses() {
        let hit = """
        [{"word":"rizz","meanings":[{"partOfSpeech":"noun","definitions":[{"definition":"<b>Romantic</b> appeal or charm."}]}]}]
        """
        let parsed = DictionaryClient.parse(Data(hit.utf8))
        XCTAssertEqual(parsed?.defs.first?.text, "Romantic appeal or charm.")
        XCTAssertEqual(parsed?.defs.first?.part, "noun")
        let miss = #"{"title":"No Definitions Found","message":"Sorry pal","resolution":"Try again"}"#
        XCTAssertNil(DictionaryClient.parse(Data(miss.utf8)))
        XCTAssertNil(DictionaryClient.parse(Data("not json".utf8)))
        XCTAssertNil(DictionaryClient.url(for: "nah id win"))
        XCTAssertEqual(DictionaryClient.url(for: "Rizz")?.absoluteString, "https://api.dictionaryapi.dev/api/v2/entries/en/rizz")
    }

    func testImCrimeDecodesWithoutHijackingCrimeQueries() {
        for q in ["i'm crime", "im crime", "I am crime", "what does i'm crime mean?"] {
            XCTAssertEqual(TestData.engine.findSlangEntry(q)?.entry.terms.first, "i'm crime", q)
        }
        for q in ["crime", "i'm criminal", "im a criminal", "crimes", "crime show", "true crime"] {
            XCTAssertNotEqual(TestData.engine.findSlangEntry(q)?.entry.terms.first, "i'm crime", q)
        }
    }

    func testImCrimeLeadsWithCryingLaughingSense() {
        let hit = TestData.engine.findSlangEntry("IM CRIME")
        XCTAssertTrue(hit?.entry.short.lowercased().contains("crying") ?? false)
        for q in ["i'm crine", "im crine", "crine"] {
            XCTAssertEqual(TestData.engine.findSlangEntry(q)?.entry.terms.first, "i'm crime", q)
        }
    }

    func testReactionSlangPackDecodesStandalone() {
        let want: [(String, String)] = [
            ("dead", "i'm dead"), ("I'm dead", "i'm dead"), ("what does dead mean?", "i'm dead"),
            ("weak", "i'm weak"), ("bro i'm crying", "i'm crying"), ("screaming", "i'm screaming"),
            ("i can't", "i can't"), ("help", "help"), ("HELP 😭", "help"), ("that sent me", "sending me"),
            ("not me", "not me"), ("son", "son"), ("straight to jail", "jail"), ("illegal", "illegal"),
            ("criminally underrated", "criminal"), ("violation", "violation"), ("wheezing", "i'm wheezing"),
        ]
        for (q, first) in want {
            let hit = TestData.engine.findSlangEntry(q)
            XCTAssertEqual(hit?.entry.terms.first, first, q)
            XCTAssertEqual(hit?.entry.wotd, false, q)
        }
    }

    func testReactionSlangDoesNotHijackOrdinarySentences() {
        let pack: Set<String> = ["i'm dead", "i'm weak", "i'm crying", "i'm screaming", "i can't", "i can't even",
            "help", "not me", "sending me", "son", "jail", "illegal", "criminal", "violation", "i'm on the floor",
            "i'm in tears", "i'm howling", "i'm losing it", "i'm crime"]
        for q in ["my phone is dead", "dead tired", "help me with math", "i can't find my keys", "weak wifi",
                  "the baby is crying", "he went to jail", "illegal parking", "parking violation",
                  "my mom sent me a text", "my son is 5", "it fell on the floor", "the dog was howling"] {
            let first = TestData.engine.findSlangEntry(q)?.entry.terms.first
            XCTAssertFalse(first.map { pack.contains($0) } ?? false, "\(q) → \(first ?? "nil")")
        }
    }

    // MARK: - Dec 2026 refresh (parity with web/tests/decode.test.mjs)

    private static let dec26Want: [(String, String)] = [
        ("word of the year 2026", "word of the year 2026"), ("what is the word of the year", "word of the year 2026"),
        ("maxxing", "maxxing"), ("what does cozymaxxing mean", "maxxing"), ("slop", "slop"), ("what is ai slop", "slop"),
        ("slopaganda", "slopaganda"), ("clanker", "clanker"), ("sludge content", "sludge"), ("doomerism", "doomerism"),
        ("p(doom)", "p(doom)"), ("microdrama", "microdrama"), ("post-literate", "post-literate"), ("rage bait", "rage bait"),
        ("parasocial", "parasocial"), ("vibe coding", "vibe coding"), ("ghost job", "ghost job"), ("friendslop", "friendslop"),
        ("cuffing season", "cuffing season"), ("unc", "unc"), ("what does unc mean", "unc"), ("huss", "huss"), ("hussing", "huss"),
        ("while they are out partying", "while they are out partying"), ("larp", "larp"), ("stop larping", "larp"),
        ("quiet on the creek", "quiet on the creek"), ("i can't do nathan", "i can't do nathan"), ("scuba", "scuba"),
        ("chopped", "chopped"), ("choppelganger", "chopped"), ("lowkenuinely", "lowkenuinely"), ("go play", "go play"),
        ("fahh", "fah"), ("tweenslop", "tweenslop"), ("w chews", "w chews"), ("l nibbles", "w chews"),
        ("i got so mad i", "i got so mad i"), ("ahh almost almost", "ahh almost almost"), ("cortisol-coded", "-coded"),
        ("whimsy", "whimsy"), ("chud", "chud"), ("clock it", "clock it"), ("ai alligator dance", "ai alligator dance"),
        ("jupiter incident 2011", "jupiter incident 2011"), ("what is the jupiter incident", "jupiter incident 2011"),
        ("system reindeer", "system reindeer"), ("jason duval apples", "jason duval apples"),
        ("jason duval method of conversation", "jason duval method of conversation"),
        ("snow leopard paws at you", "snow leopard paws at you"), ("bicep heart", "bicep heart"), ("waist heart", "bicep heart"),
        ("i hate chess", "i hate chess"), ("one day little viking", "one day little viking"),
        ("pirate shop token", "pirate shop token"),
    ]

    func testDec2026PackDecodesAndStaysOutOfWordOfTheDay() {
        for (q, first) in Self.dec26Want {
            let hit = TestData.engine.findSlangEntry(q)
            XCTAssertEqual(hit?.entry.terms.first, first, q)
            XCTAssertEqual(hit?.entry.wotd, false, q)
        }
    }

    func testDec2026PackDoesNotHijackOrdinarySentences() {
        let pack = Set(Self.dec26Want.map { $0.1 })
        for q in ["go play outside", "my job is boring", "the year was long", "I got so mad at my brother",
                  "we saw a snow leopard at the zoo", "Rudolph is a reindeer", "that dance was fun", "I love apples",
                  "it is almost done", "he clocked out early", "a ghost story", "can you play chess with me",
                  "my heart hurts", "the system is down", "quiet please", "jupiter is a planet", "alligator", "reindeer",
                  "viking", "chess", "heart", "token", "creek", "pirate", "cozy night in", "that was a drama",
                  "a funny word", "friend", "season finale tonight"] {
            let first = TestData.engine.findSlangEntry(q)?.entry.terms.first
            XCTAssertFalse(first.map { pack.contains($0) } ?? false, "\(q) → \(first ?? "nil")")
        }
    }

    func testUpdatedEntriesCarry2026Facts() {
        let mog = TestData.engine.findSlangEntry("mogging")?.entry
        XCTAssertTrue(mog?.explain.contains("Collins") ?? false)
        XCTAssertTrue(mog?.explain.contains("210%") ?? false)
        XCTAssertTrue(TestData.engine.findSlangEntry("6-7")?.entry.explain.contains("Banished Words") ?? false)
        XCTAssertEqual(TestData.engine.findSlangEntry("crashout")?.entry.terms.first, "crash out")
    }
}
