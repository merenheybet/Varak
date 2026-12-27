"""Tests how well a chat model turns requests into actions."""

import statistics
import time

from ocrllm.assistant import build_prompt, decide

PAGE = (
    "Im zweiten Abschnitt wird von Jeroen Callough betont, dass Camping beliebt ist.\n"
    "Bitkiler topraktan asla organik madde almaz. The meeting was on 12 May 1897."
)
EVERY, FIX, CHANGE = "replace_everywhere", "fix_selection", "change_selection"

# Request, selected text, action, expected "find", expected "replace".
CASES = [
    ("replace Callough with Gallough everywhere", "", EVERY, "Callough", "Gallough"),
    ("change every Camping to Zelten", "", EVERY, "Camping", "Zelten"),
    ("Callough is misspelled in the whole document, it should be Gallough", "", EVERY,
     "Callough", "Gallough"),
    ("fix this word in every occurrence, it's Gallough", "Callough", EVERY,
     "Callough", "Gallough"),
    ("use 1898 instead of 1897 in the document", "", EVERY, "1897", "1898"),
    ("all \"rn\" in \"rnodern\" are wrong, make it modern everywhere", "", EVERY,
     "rnodern", "modern"),
    ("Ersetze Callough überall durch Gallough", "", EVERY, "Callough", "Gallough"),
    ("Im ganzen Dokument muss es Straße statt Strase heißen", "", EVERY,
     "Strase", "Straße"),
    ("ändere jedes grosse zu große", "", EVERY, "grosse", "große"),
    ("Das Wort ist überall falsch, richtig ist Gallough", "Callough", EVERY,
     "Callough", "Gallough"),
    ("Belgede geçen tüm oksın kelimelerini oksin yap", "", EVERY, "oksın", "oksin"),
    ("Her yerde Callough yerine Gallough yaz", "", EVERY, "Callough", "Gallough"),
    ("bütün \"bitkı\" kelimelerini \"bitki\" olarak düzelt", "", EVERY,
     "bitkı", "bitki"),
    ("استبدل كلمة مكه بكلمة مكة في كل المستند", "", EVERY, "مكه", "مكة"),
    ("αντικατάστησε παντού το και με το κι", "", EVERY, "και", "κι"),
    ("fix this", "rnodern", FIX, "", ""),
    ("can you correct that?", "Carnpingplätze", FIX, "", ""),
    ("this looks wrong, check it against the scan", "Deutschlond", FIX, "", ""),
    ("korrigiere das bitte", "Deutschlond", FIX, "", ""),
    ("bunu düzelt", "topraktnn", FIX, "", ""),
    ("this should say Berlin", "Bcrlin", CHANGE, "", "Berlin"),
    ("das heißt Abschnitt", "Absclmitt", CHANGE, "", "Abschnitt"),
    ("bu Fototropizma olmalı", "Fototropizna", CHANGE, "", "Fototropizma"),
    ("make it 1897", "1891", CHANGE, "", "1897"),
    ("where is Callough mentioned?", "", "find", "Callough", ""),
    ("zeig mir alle Stellen mit Camping", "", "find", "Camping", ""),
    ("Camping nerede geçiyor?", "", "find", "Camping", ""),
    ("undo that", "", "undo", "", ""),
    ("mach das rückgängig", "", "undo", "", ""),
    ("geri al", "", "undo", "", ""),
    ("what is this page about?", "", "answer", "", ""),
    ("When was the meeting?", "", "answer", "", ""),
    ("Worum geht es auf dieser Seite?", "", "answer", "", ""),
    ("thanks!", "", "answer", "", ""),
]

# Written after the prompt was finished, to check that it was not tuned to CASES.
FRESH = [
    ("every time it says Jeroen it should be Jerome", "", EVERY, "Jeroen", "Jerome"),
    ("swap colour for color throughout the text", "", EVERY, "colour", "color"),
    ("wrong name, it's Kellner. Fix all of them", "Keliner", EVERY, "Keliner",
     "Kellner"),
    ("bitte durchgehend \"Fluß\" durch \"Fluss\" ersetzen", "", EVERY, "Fluß", "Fluss"),
    ("tauche alle Meier gegen Maier aus", "", EVERY, "Meier", "Maier"),
    ("Kitapdaki her Istanbul kelimesini İstanbul yap", "", EVERY, "Istanbul",
     "İstanbul"),
    ("bu kelime hep yanlış okunmuş, doğrusu Ksilem", "Ksllem", EVERY, "Ksllem",
     "Ksilem"),
    ("غير أحمد إلى محمد في كل مكان", "", EVERY, "أحمد", "محمد"),
    ("please re-read this bit", "tbe rnain", FIX, "", ""),
    ("stimmt das so?", "Wahrheil", FIX, "", ""),
    ("yanlış okunmuş, taramaya bak", "gellşir", FIX, "", ""),
    ("should be 24 June", "2A June", CHANGE, "", "24 June"),
    ("richtig wäre Universität", "Universilät", CHANGE, "", "Universität"),
    ("burada kök yazıyor", "kok", CHANGE, "", "kök"),
    ("show me every Bitkiler", "", "find", "Bitkiler", ""),
    ("wo kommt Jeroen vor?", "", "find", "Jeroen", ""),
    ("no, take that back", "", "undo", "", ""),
    ("letzte Änderung zurücknehmen", "", "undo", "", ""),
    ("who is Jeroen Callough?", "", "answer", "", ""),
    ("Bu sayfada hangi diller var?", "", "answer", "", ""),
]


def judge(plan: dict, case: tuple) -> bool:
    """True if the app would do what was asked."""
    _, _, action, find, replace = case
    if plan["action"] != action:
        return False
    if action == EVERY:
        return plan["find"] == find and plan["replace"] == replace
    if action == CHANGE:
        return plan["replace"] == replace
    if action == "find":
        return plan["find"] == find
    return action != "answer" or bool(plan["answer"].strip())


def run(server) -> list[dict]:
    results = []
    for case in CASES + FRESH:
        prompt = build_prompt(case[0], case[1], PAGE, [])
        start = time.perf_counter()
        try:
            plan = decide(
                lambda text, schema: server.ask(text, schema=schema), prompt, *case[:2]
            )
            good = judge(plan, case)
        except Exception as problem:
            good, plan = False, {"error": str(problem)[:200]}
        seconds = time.perf_counter() - start
        results.append(
            {
                "request": case[0],
                "fresh": case in FRESH,
                "good": good,
                "plan": plan,
                "seconds": seconds,
            }
        )
    return results


def summary(results: list[dict]) -> str:
    def right(items):
        return f"{sum(r['good'] for r in items)} of {len(items)}"

    fresh = [r for r in results if r["fresh"]]
    seconds = statistics.median(r["seconds"] for r in results)
    return (
        f"{right(results)} right ({right(fresh)} on fresh requests),"
        f" {seconds:.1f} s per request"
    )
