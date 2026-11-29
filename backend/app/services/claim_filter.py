"""Withholds AI sentences that declare a verdict on a hypothesis, or a cause as established.

Applied to every live AI reply before it is shown or stored (AIService.generate), and again when an
older saved interpretation is read.

IT IS A WORDING FILTER AND IT CAN BE EVADED. A rephrasing it does not know will get through, and it
sometimes withholds a harmless sentence. It reduces what slips past the verdict policy; it cannot
guarantee that free text never declares a verdict. Only not showing free text could do that.
"""

import re

WITHHELD = (
    "[A statement was withheld: LabMate does not let AI text declare a hypothesis supported or contradicted, "
    "or a cause established.]"
)


def _words(pattern: str) -> re.Pattern:
    return re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE)


_ABOUT_A_PREDICTION = _words(
    r"hypothes[ie]s|hypothesi[sz]ed|prediction|predictions|predicted|predicts|expectations?|expected|theor(?:y|ies)|"
    r"claims?|conjecture|idea"
)
_STANCE = _words(
    r"support\w*|contradict\w*|confirm\w*|disconfirm\w*|refut\w*|reject\w*|accept\w*|validat\w*|invalidat\w*|"
    r"verif\w*|prov(?:e|es|ed|en|ing)|disprov\w*|falsif\w*|consistent|inconsistent|agree\w*|disagree\w*|match\w*|"
    r"against|corroborat\w*|substantiat\w*|borne out|bears? (?:it )?out|holds?(?: true| up)?|held (?:true|up)|true|"
    r"false|correct|incorrect|wrong|right|in line with|in accord\w*|evidence (?:for|against)|upheld|uphold\w*|"
    r"as predicted|as expected"
)
_EVIDENCE = _words(
    r"data|results?|observations?|findings|trends?|measurements|experiments?|analysis|evidence|values|graph|fit"
)
_VERDICT_VERB = _words(
    r"support(?:s|ed|ing)?|contradict\w*|confirm\w*|prov(?:e|es|ed|en|ing)|disprov\w*|refut\w*|validat\w*|"
    r"corroborat\w*|(?:demonstrat|establish)\w* that"
)
_BARE_VERDICT = re.compile(
    r"^\W*(?:yes\W+)?(?:this|that|it)\s+(?:\w+ly\s+)?(?:supports?|contradicts?|confirms?|proves?|refutes?)\b",
    re.IGNORECASE,
)
# wording that declines to judge; it must come before the stance word, with no "but" in between
_DECLINES = _words(
    r"cannot|can't|can not|could not|unable to|not possible to|impossible to|too early to|no verdict|not enough|"
    r"insufficient|(?:does|do) not (?:prove|establish|show|confirm|allow|tell|demonstrate)|"
    r"(?:doesn't|don't) (?:prove|establish|show|confirm)|not (?:prove[sdn]?|proof)|never proves?|whether|"
    r"to (?:see|check|test|find out|determine|assess) if"
)
_CONTRAST = _words(r"but|however|yet|although|though|nevertheless|still")

_CAUSE = _words(
    r"caus(?:es(?!\s+of\b)|ed|ing)|cause(?!s?\s+of\b)|(?:is|are|was|were) due to|due to|because of|"
    r"responsible for|leads? to|led to|results? in|resulted in|resulting in|driven by|"
    r"(?:prov\w*|show[sn]?|demonstrat\w*|establish\w*|confirm\w*) (?:a )?caus\w*|"
    r"causal (?:link|relationship|effect|connection) (?:is|was|has been|have been) "
    r"(?:established|proven|shown|confirmed|demonstrated)|causation (?:is|was|has been) (?:established|proven|shown)"
)
# a claim that a cause has been shown: withheld in every field, including those that may name possible causes
_PROOF_OF_CAUSE = re.compile(
    r"\b(?:prov(?:e|es|ed|en|ing)|proof|demonstrat\w*|establish\w*|confirm\w*|show(?:s|ed|n)?)\b[^.!?]*?"
    r"\b(?:caus\w*|due to|because|responsible for|leads? to|led to|results? in)\b",
    re.IGNORECASE,
)
_HEDGE = _words(r"may|might|could|can|would|possib\w*|perhaps|potential\w*|whether|if|suspect\w*")
_NEGATED = _words(r"not|no|cannot|can't|doesn't|don't|never|without|neither|nor|isn't|insufficient")

# fields whose whole purpose is to say what could cause harm or error, or to state a question to be tested
CAUSAL_ALLOWED = {
    "safety_considerations", "potential_error_sources", "potential_experimental_errors", "hypothesis",
    "research_question", "research_objective",
}


def _declined(sentence: str, position: int) -> bool:
    for found in _DECLINES.finditer(sentence):
        if found.start() <= position and not _CONTRAST.search(sentence[found.end():max(found.end(), position)]):
            return True
    return False


def _declares_verdict(sentence: str) -> bool:
    candidates = []
    if _ABOUT_A_PREDICTION.search(sentence):
        candidates += list(_STANCE.finditer(sentence))
    if _EVIDENCE.search(sentence):
        candidates += list(_VERDICT_VERB.finditer(sentence))
    bare = _BARE_VERDICT.search(sentence)
    if bare:
        return True
    return any(not _declined(sentence, found.start()) for found in candidates)


def _declares_cause(sentence: str) -> bool:
    if sentence.rstrip().endswith("?"):
        return False
    for found in _CAUSE.finditer(sentence):
        before = _CONTRAST.split(sentence[:found.start()])[-1]
        if not (_HEDGE.search(before) or _NEGATED.search(before) or _declined(sentence, found.start())):
            return True
    return False


def _declares_proven_cause(sentence: str) -> bool:
    if sentence.rstrip().endswith("?"):
        return False
    for found in _PROOF_OF_CAUSE.finditer(sentence):
        before = _CONTRAST.split(sentence[:found.start()])[-1]
        if not (_NEGATED.search(before) or _declined(sentence, found.start()) or _HEDGE.search(before)):
            return True
    return False


def declares(sentence: str, *, check_cause: bool = True) -> bool:
    return (
        _declares_verdict(sentence)
        or _declares_proven_cause(sentence)
        or (check_cause and _declares_cause(sentence))
    )


def _clean_text(text: str, check_cause: bool) -> tuple[str, int]:
    if WITHHELD in text:  # already filtered once: the notice is never itself examined or joined to a neighbour
        results = [_clean_text(part, check_cause) for part in text.split(WITHHELD)]
        return WITHHELD.join(part for part, _ in results), sum(count for _, count in results)
    pieces = re.split(r"((?<=[.!?])\s+|\n)", text)  # separators are kept at the odd positions
    count = 0
    for index in range(0, len(pieces), 2):
        if pieces[index] and declares(pieces[index], check_cause=check_cause):
            pieces[index] = WITHHELD
            count += 1
    return "".join(pieces), count


def withhold_verdicts(value):
    """For saved text of unknown origin: every string, anywhere inside, loses sentences that declare a verdict."""
    if isinstance(value, str):
        return _clean_text(value, False)[0]
    if isinstance(value, dict):
        return {key: withhold_verdicts(item) for key, item in value.items()}
    if isinstance(value, list):
        return [withhold_verdicts(item) for item in value]
    return value


def withhold(content, key: str = "") -> tuple[object, int]:
    """Cleans every text value of a reply. Returns the cleaned copy and how many statements were withheld."""
    check_cause = key not in CAUSAL_ALLOWED
    if isinstance(content, str):
        return _clean_text(content, check_cause)
    if isinstance(content, dict):
        cleaned, total = {}, 0
        for name, value in content.items():
            if name == "hypothesis_assessment":  # replaced as a whole by the verdict policy
                cleaned[name] = value
                continue
            cleaned[name], count = withhold(value, name)
            total += count
        return cleaned, total
    if isinstance(content, list):
        if key == "follow_up_questions":  # buttons the user can press: drop rather than replace
            kept = [q for q in content if not declares(q)]
            return kept, len(content) - len(kept)
        results = [withhold(item, key) for item in content]
        return [value for value, _ in results], sum(count for _, count in results)
    return content, 0


_CAUSE_QUESTION = re.compile(
    r"^\W*(?:does|do|did|is|are|was|were|can|could|will|would|has|have|should|may)\b.*"
    r"\b(?:caus\w*|due to|because of|responsible for|leads? to)\b",
    re.IGNORECASE,
)


def asks_for_verdict(question: str) -> bool:
    """A question asking the AI to judge a hypothesis or to assert a cause. Such questions are not sent."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n", question):
        if _ABOUT_A_PREDICTION.search(sentence) and _STANCE.search(sentence):
            return True
        if _EVIDENCE.search(sentence) and _VERDICT_VERB.search(sentence):
            return True
        if _CAUSE_QUESTION.search(sentence):
            return True
    return False
