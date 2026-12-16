"""Detect questions inside pasted conversations and build a compact prompt."""
import difflib
import re

EXTRACTION_MIN_CHARS = 30
QUESTION_WORDS = {
    "what", "why", "how", "when", "where", "who", "whom", "which", "whose", "is", "are",
    "can", "could", "should", "would", "will", "do", "does", "did", "explain", "define",
    "describe", "compare", "list", "name",
}
STOPWORDS = QUESTION_WORDS | {
    "a", "an", "the", "of", "to", "in", "on", "for", "and", "or", "me", "you", "i", "we",
    "it", "this", "that", "with", "about", "between", "difference", "please", "tell", "my",
    "your", "be", "was", "were", "there", "us", "teach", "work", "works", "mean", "means",
}

_SENT_SPLIT = re.compile(r"(?<=[.?!])\s+|\n+")
_SPEAKER = re.compile(r"^\s*[\w .'-]{1,24}:\s+")       # "Interviewer: ..."
_TEACH = re.compile(r"^\s*teach\s+me(?:\s+about)?\s+(.+?)[\s.?!]*$", re.I | re.S)


def is_extraction_mode(text):
    """Spec rule: longer than 30 chars OR contains a question mark."""
    text = text.strip()
    return len(text) > EXTRACTION_MIN_CHARS or "?" in text


def extract_questions(text, limit=5):
    """Return up to `limit` question sentences found in the text."""
    found = []
    for raw in _SENT_SPLIT.split(text):
        sentence = _SPEAKER.sub("", raw).strip()
        if not sentence:
            continue
        words = sentence.lower().split()
        is_question = sentence.endswith("?") or (
            len(words) >= 3 and (words[0].strip(",") in QUESTION_WORDS or sentence.lower().startswith("tell me")))
        if is_question and sentence not in found:
            found.append(sentence)
    return found[:limit]


def build_user_prompt(text):
    """Return (prompt, mode, questions).

    Short / single questions are sent as-is (fewest tokens). Long pasted
    conversations get a hint listing the detected questions.
    """
    text = text.strip()
    if not is_extraction_mode(text):
        return text, "quick", []
    questions = extract_questions(text)
    if len(questions) > 1 or (questions and len(text) > 120):
        listed = "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
        prompt = (f"Conversation:\n\"\"\"\n{text}\n\"\"\"\n\nDetected questions:\n{listed}\n\n"
                  "Answer each detected question in the required format (one ❓ block per question).")
        return prompt, "extraction", questions
    return text, "quick" if questions else "extraction", questions


FILLERS = {"so", "and", "okay", "ok", "um", "uh", "well", "now", "alright", "right", "then",
           "but", "also", "just", "hey", "next", "actually", "and"}
ASK_PHRASES = {"tell me", "walk me", "give me", "help me", "talk about", "take me"}


def looks_like_question(text):
    """Live speech has no punctuation, so detect questions from the opening words."""
    text = text.strip()
    if text.endswith("?"):
        return True
    words = [w.strip(",.!").lower() for w in text.split()]
    while words and words[0] in FILLERS:
        words.pop(0)
    if len(words) < 3:
        return False
    head = " ".join(words[:5])
    return (words[0] in QUESTION_WORDS or " ".join(words[:2]) in ASK_PHRASES
            or "can you" in head or "could you" in head or "do you know" in head)


FOLLOW_OPENERS = ("and", "also", "or", "but", "plus", "then", "what about", "how about", "what if",
                  "and if", "so how", "so what", "why not", "in that case", "same for", "instead")
CONTINUE_WORDS = {"and", "or", "also", "plus", "into", "in", "on", "with", "for", "to", "of", "about",
                  "from", "because", "but", "like", "including", "versus", "vs", "without", "across"}
DANGLING = CONTINUE_WORDS | {"the", "a", "an", "is", "are", "was", "were", "have", "has", "had", "do",
                             "does", "did", "can", "could", "would", "should", "will", "you", "we",
                             "they", "my", "our", "your", "their", "um", "uh", "so", "if", "that",
                             "which", "what", "how", "when", "where", "why", "who", "explain", "tell",
                             "me", "us", "it", "this", "any", "some", "someone", "anyone"}


def _words(text):
    return [w.strip(",.!?;:").lower() for w in (text or "").split() if w.strip(",.!?;:")]


def question_start(text):
    """True if this fragment *begins* a question (it may still be unfinished: "can you")."""
    if text.strip().endswith("?"):
        return True
    words = _words(text)
    if is_followup(text):
        return True
    while words and words[0] in FILLERS:
        words.pop(0)
    return bool(words) and (words[0] in QUESTION_WORDS or " ".join(words[:2]) in ASK_PHRASES
                            or "can you" in " ".join(words[:4]) or "could you" in " ".join(words[:4]))


def is_followup(text):
    """'and what about MPLS', 'what if it fails' -> refers back to the previous question."""
    head = " ".join(_words(text)[:3])
    return any(head == o or head.startswith(o + " ") for o in FOLLOW_OPENERS)


def is_incomplete(text):
    """Speech cut off mid-sentence by a pause: 'did someone configure SD-WAN into the'."""
    words = _words(text)
    return len(words) < 3 or words[-1] in DANGLING


def continues(text):
    """Fragment that carries on the previous sentence: 'into the network', 'and the firewall'."""
    words = _words(text)
    return bool(words) and words[0] in CONTINUE_WORDS


_TERM = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#./-]*")
_ALIAS = re.compile(r"^\s*(.+?)\s*=\s*(.+?)\s*$")


def context_aliases(context):
    """Lines like 'SD-WAN = SSB Bank, SD VAN' -> {'ssbbank': 'SD-WAN', 'sdvan': 'SD-WAN'}."""
    aliases = {}
    for line in re.split(r"[\n;]+", context or ""):
        match = _ALIAS.match(line)
        if not match:
            continue
        term = match.group(1).strip(" -—:")
        for heard in re.split(r",|/|\bor\b", match.group(2)):
            key = _squash(heard)
            if len(key) >= 2:
                aliases[key] = term
    return aliases


def context_terms(context, limit=200):
    """Distinctive terms from the meeting context: acronyms (SD-WAN, BGP), product names (Fortinet).

    Plain words and words capitalised only because they start a sentence are skipped.
    The 'heard as' side of alias lines (after '=') is not a term.
    """
    context = "\n".join(line.split("=", 1)[0] for line in re.split(r"[\n;]+", context or ""))
    terms = []
    for match in _TERM.finditer(context):
        word = match.group(0).strip(".-/")
        if len(word) < 2 or word.lower() in STOPWORDS or not any(c.isalpha() for c in word):
            continue  # plain numbers ("2023", "12") would wrongly "correct" other numbers
        before = context[:match.start()].rstrip()
        sentence_start = not before or before[-1] in ".:;!?\n—-"
        distinctive = (word.isupper() or "-" in word or any(c.isdigit() for c in word)
                       or any(c.isupper() for c in word[1:])
                       or (word[0].isupper() and not sentence_start))
        if distinctive and word not in terms:
            terms.append(word)
    return terms[:limit]


def _squash(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


_SOUND = str.maketrans("bpvwfdtszxcqgkmnlr", "bbbbbddssskkkknnll")


def _sound(text):
    """Rough sound key: similar consonants grouped, vowels dropped, repeats collapsed.
    'SD-WAN' and 'SSB Bank' both start s-?-b-n -> close; 'network' does not."""
    key = re.sub(r"[^bdskln]", "", _squash(text).translate(_SOUND))
    return re.sub(r"(.)\1+", r"\1", key)


def _acronym(term):
    return "-" in term or sum(c.isupper() for c in term) >= 2


def autocorrect(text, terms, aliases=None):
    """Fix misheard terms locally using the meeting context ("SD VAN" / "SSB Bank" -> "SD-WAN").

    1. Aliases the user wrote in the context ('SD-WAN = SSB Bank') are replaced first.
    2. 1-3 word windows are compared with each term by spelling, and acronym terms
       also by sound. Windows containing ordinary words ("is", "the") are skipped.
    """
    keys = {_squash(t): t for t in terms if len(_squash(t)) >= 3}
    aliases = aliases or {}
    if not keys and not aliases:
        return text
    words, out, i = text.split(), [], 0
    while i < len(words):
        best = None
        for n in (3, 2, 1):
            if i + n > len(words):
                continue
            window = words[i:i + n]
            chunk = _squash("".join(window))
            if chunk in aliases:
                best = (2.0, n, aliases[chunk])
                break
            # multi-word windows must not swallow ordinary words ("is fortinet" -> keep "is")
            if n > 1 and any(_squash(w) in STOPWORDS or _squash(w) in FILLERS for w in window):
                continue
            if len(chunk) < 3 or chunk in STOPWORDS:
                continue
            # sound matching only for acronym-looking speech ("SSB Bank", "SD VAN"), so
            # ordinary words such as "backup" are never turned into "BGP"
            sound = _sound(chunk) if any(len(w.strip(",.?!")) >= 2 and w.strip(",.?!").isupper()
                                         for w in window) else ""
            for key, term in keys.items():
                if chunk == key:
                    score = 1.0
                else:
                    score = 0.0
                    if abs(len(key) - len(chunk)) <= 3:
                        cutoff = 0.75 if len(key) <= 6 else 0.86
                        ratio = difflib.SequenceMatcher(None, chunk, key).ratio()
                        score = ratio if ratio >= cutoff else 0.0
                    term_sound = _sound(key)
                    if (not score and _acronym(term) and len(term_sound) >= 3 and sound
                            and sound[0] == term_sound[0] and abs(len(sound) - len(term_sound)) <= 1):
                        ratio = difflib.SequenceMatcher(None, sound, term_sound).ratio()
                        # weaker than any spelling match; longer windows lose ties
                        score = ratio * 0.7 - 0.01 * n if ratio >= 0.75 else 0.0
                if score and (best is None or score > best[0]):
                    best = (score, n, term)
        if best:
            _, n, term = best
            tail = re.search(r"[?.!,]+$", words[i + n - 1])
            out.append(term + (tail.group(0) if tail else ""))
            i += n
        else:
            out.append(words[i])
            i += 1
    return " ".join(out)


def pick_alternative(options, terms):
    """From the recogniser's alternatives, keep the one that mentions the most meeting terms.
    Ties keep the recogniser's own order (most confident first)."""
    keys = [_squash(t) for t in terms or [] if len(_squash(t)) >= 2]
    if not keys:
        return options[0]
    return max(options, key=lambda o: (sum(k in _squash(o) for k in keys), -options.index(o)))


def parse_teach_request(text):
    """'Teach me about X' -> 'X', else None."""
    match = _TEACH.match(text)
    return match.group(1).strip() if match else None


def extract_topic(text, max_words=3):
    """Cheap local topic guess for learning stats (no model call)."""
    teach = parse_teach_request(text)
    if teach:
        return teach[:60]
    questions = extract_questions(text)
    source = questions[0] if questions else text
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.-]*", source)
             if w.lower() not in STOPWORDS and len(w) > 1]
    return " ".join(words[:max_words]).strip(".-") or None
