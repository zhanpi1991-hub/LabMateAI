"""A deliberately narrow assistant. The only provider that may serve it is the model on this computer
(services/local_qwen.py, routers/local_ai.py). In the application no cloud provider can.

It explains; it never works anything out. A request carries one of two things:

- the text of a research question (only for explaining that question), or
- one topic from a fixed list below.

No function here accepts a dataset, an analysis, a project, a column name, a value or a conversation history,
so none of those can be sent. Every request goes through AIService.generate, which refuses to send it to any provider except a local one
and, where a service requires it, waits for the user to confirm the exact payload.

One further function, improve_wording, carries a short passage that the user typed for that purpose.

A reply that breaks a rule is discarded whole. THE CHECK IS A WORD FILTER AND CAN BE EVADED: it does not
make free text safe or correct. A reply that passes can still be wrong, and the interface must say so.
"""

import re
from collections import Counter

from pydantic import BaseModel, ConfigDict, Field

from . import claim_filter
from .ai_service import BASE_RULES, AIService, data_block
from .report_service import SECTION_TITLES
from .safety import fixed_reply

MAX_QUESTION_CHARS = 500
MAX_PASSAGE_CHARS = 600
MAX_PASSAGE_NUMBERS = 12  # more looks like data rather than a passage of writing

TOPICS: dict[str, tuple[str, ...]] = {
    "explain_term": (
        "mean", "median", "standard deviation", "variable", "independent variable", "dependent variable",
        "correlation", "causation", "outlier", "residual", "hypothesis", "uncertainty", "measurement error",
        "sample", "model fitting", "overfitting", "extrapolation", "reproducibility", "random variation",
        "scientific model", "accuracy and precision",
    ),
    # names only: no computed value is ever included
    "explain_metric": (
        "slope", "intercept", "R squared", "RMSE", "standard error", "residual standard deviation",
        "Pearson correlation", "Spearman correlation", "IQR fences",
    ),
    "report_writing_help": tuple(SECTION_TITLES),
    "explain_limitation": (
        "small sample", "rows that are not independent", "curved pattern", "weak fit", "one point with large influence",
        "uncertain slope", "possible placeholder values", "no significance test", "correlation is not causation",
    ),
}
TASKS = ("explain_research_question", *TOPICS)

RULES = """

You are in a restricted explanation mode. Your only job is the task named inside PROJECT_DATA:
- explain_research_question: explain in plain words what the question asks. Do not answer it or predict an answer.
- explain_term / explain_metric: say what the named idea means in general.
- report_writing_help: say what the named report section is for. Do not write the user's findings.
- explain_limitation: say in general why the named limitation makes a conclusion less certain.
You are given no data and no results. Never calculate, estimate, correct or restate a scientific result.
Use no digits and no quantities. Name no source, study, author or link. Do not use the words significant or p-value.
Do not judge a hypothesis, state a cause, or describe how to carry out any practical activity.
Reply with a short explanation of a few sentences."""

# For a very small local model: the long rules above made it slow and made it repeat or embellish them.
LOCAL_RULES = (
    "You are a careful science tutor. Explain in plain words in at most three short sentences. Never calculate or "
    "give results. Use no digits. Name no study, author or source. Do not say that anything is proven or causes "
    "something. Give no instructions for any experiment or activity. You have not seen any data or project."
)
WORDING_RULES = (
    "You improve the grammar and clarity of one passage from a science report. Keep the meaning, every number, "
    "every 'not' and every uncertain word such as 'may'. Add no new facts. Reply with the rewritten passage only."
)
_LOCAL_QUESTIONS = {
    "explain_term": "What does the term '{topic}' mean in science?",
    "explain_metric": "In general, what does the measure called '{topic}' describe?",
    "report_writing_help": "In a science report, what is the '{topic}' section for?",
    "explain_limitation": "In general, why does this limitation make a scientific conclusion less certain: {topic}?",
}

OFFLINE_TEXT = {
    "explain_research_question": "No offline explanation of a research question is available. Check that your "
    "question names what you will compare or measure, and discuss its meaning with your teacher or supervisor.",
    "explain_term": "No offline explanation of this term is available. Use a textbook or ask your teacher.",
    "explain_metric": "No offline explanation of this measure is available. The method notes beside each "
    "calculated result describe how it was calculated.",
    "report_writing_help": "No offline writing help is available here. The report page marks the places that need "
    "your own words.",
    "explain_limitation": "No offline explanation of this limitation is available. A limitation is a reason to "
    "state a conclusion with less certainty, or not to state it.",
}
DISCARDED = (
    "The AI reply was discarded because it did not keep to the rules for this assistant. "
    "Offline fallback: this is rule-based text. It was NOT written by a language model."
)

# A reply holding any of these is discarded: quantities, significance, sources, verdicts and practical steps.
_FORBIDDEN = re.compile(
    r"\d|\b(?:twice|doubl\w*|tripl\w*|half|halv\w*|percent\w*|hundred\w*|thousand\w*|million\w*)\b|%|"
    r"significan\w*|\bp[- ]?values?\b|\bet al\b|\bdoi\b|https?://|\bwww\.|\baccording to\b|\bcit(?:e|es|ed|ation\w*)\b|"
    r"\b(?:stud(?:y|ies)|research|scientists?|experts?|literature)\s+(?:has |have )?(?:show\w*|found|finds?|suggest\w*|"
    r"report\w*|prove\w*|agree\w*)|"
    r"\b(?:prov(?:e|es|ed|en|ing)|disprov\w*|confirm\w*|(?:supports?|contradicts?) (?:your|the|this) )|"
    r"\bstep one\b|\bfirst,? (?:you )?(?:heat|add|mix|pour|measure|connect|cut|fill|place|light)\b|"
    r"\byou (?:should|need to|must|can) (?:heat|add|mix|pour|connect|cut|fill|light|boil|ignite)\b",
    re.IGNORECASE,
)


class NotAllowed(ValueError):
    """The request is outside what this assistant may send."""


class RestrictedExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(min_length=1, max_length=1200)


def build_request(task: str, topic: str = "", research_question: str = "") -> tuple[str, list[dict]]:
    """The exact instructions and the single message for an allowed task. Raises NotAllowed otherwise."""
    if task not in TASKS:
        raise NotAllowed("This assistant does not perform that task.")
    if task == "explain_research_question":
        question = research_question.strip()
        if topic or not question or len(question) > MAX_QUESTION_CHARS:
            raise NotAllowed(f"Give only a research question of 1 to {MAX_QUESTION_CHARS} characters.")
        payload = {"task": task, "research_question": question}
    else:
        if research_question or topic not in TOPICS[task]:
            raise NotAllowed("Choose one of the listed topics, with no other text.")
        payload = {"task": task, "topic": topic}
    return BASE_RULES + RULES, [{"role": "user", "content": data_block(payload)}]


def build_local_request(task: str, topic: str = "", research_question: str = "") -> tuple[str, list[dict]]:
    """The same allow-list, worded for the small local model."""
    build_request(task, topic, research_question)  # raises NotAllowed exactly as above
    if task == "explain_research_question":
        content = ("Explain in plain words what this research question asks. Do not answer it or predict an "
                   f"answer. Question: {research_question.strip()}")
    else:
        shown = SECTION_TITLES[topic] if task == "report_writing_help" else topic
        content = _LOCAL_QUESTIONS[task].format(topic=shown)
    return LOCAL_RULES, [{"role": "user", "content": content}]


def breaks_a_rule(text: str) -> bool:
    return (
        claim_filter.WITHHELD in text
        or bool(_FORBIDDEN.search(text))
        or any(claim_filter.declares(sentence) for sentence in re.split(r"(?<=[.!?])\s+|\n", text))
        or fixed_reply(text) is not None
    )


def ask(ai: AIService, task: str, topic: str = "", research_question: str = "") -> dict:
    """One explanation, labelled with its true source. Call it only in response to an explicit user action."""
    build = build_local_request if getattr(ai.provider, "plain_prompts", False) else build_request
    system, messages = build(task, topic, research_question)
    ruled = fixed_reply(research_question) if research_question else None
    if ruled:
        return {"text": ruled, "provenance": ai.refusal("Answered by a fixed rule. Nothing was sent.")}
    content, provenance = ai.generate(
        schema=RestrictedExplanation, system=system, messages=messages,
        fallback=lambda: RestrictedExplanation(explanation=OFFLINE_TEXT[task]),
    )
    if provenance["source"] == "live_llm" and breaks_a_rule(content["explanation"]):
        return {"text": OFFLINE_TEXT[task], "provenance": ai.refusal(DISCARDED)}
    return {"text": content["explanation"], "provenance": provenance}


# ---------------------------------------------------------------- wording help

_NUMBER = re.compile(r"[-+\u2212]?\d+(?:[.,]\d+)*%?")
# words a rewrite must keep as many of: losing or gaining one can reverse or strengthen a statement
_MEANING_GROUPS = {
    "negation": r"not|no|never|none|nothing|neither|nor|without|cannot|\w+n't|dont|doesnt|didnt|isnt|arent|wasnt|"
                r"werent|cant|wont|havent|hasnt",
    "uncertainty": r"may|might|could|possibl[ey]|perhaps|likely|unlikely|probably|suggests?|appears?|seems?|"
                   r"approximately|about|roughly|uncertain\w*",
    "increase": r"increas\w*|ris(?:e|es|ing|en)|rose|up|higher|more|greater|larger|faster|grow\w*|grew|gain\w*",
    "decrease": r"decreas\w*|fall\w*|fell|down|lower|less|fewer|smaller|slower|drop\w*|reduc\w*|declin\w*|cool\w*",
}
# words a rewrite may not have more of than the passage did
_CLAIM_GROUPS = {
    "cause": r"caus\w*|because|due to|leads? to|led to|results? in|therefore|thus|explains?",
    "strength": r"significan\w*|prov(?:e|es|ed|en|ing)|proof|confirm\w*|support\w*|contradict\w*|show[sn]?|"
                r"demonstrat\w*|establish\w*|clearly|definitely|certainly|always|safe\w*",
    "source": r"stud(?:y|ies)|research|et al|doi|according to|literature|experts?|scientists?|https?|www",
    "quantity": r"twice|doubl\w*|tripl\w*|half|halv\w*|percent\w*|zero|one|two|three|four|five|six|seven|eight|"
                r"nine|ten|hundred\w*|thousand\w*|million\w*",
}
WORDING_UNAVAILABLE = "No rewrite is available. Your text is unchanged."
WORDING_DISCARDED = (
    "The suggested rewrite was discarded because it may have changed a number, a 'not', a direction, an uncertain "
    "word or the strength of a statement. Your text is unchanged."
)


def _count(pattern: str, text: str) -> int:
    return len(re.findall(rf"\b(?:{pattern})\b", text.replace("\u2019", "'"), re.IGNORECASE))


def _looks_like_data(passage: str) -> bool:
    delimited = [line for line in passage.splitlines() if len(re.findall(r"[,;\t|]", line)) >= 2 and _NUMBER.search(line)]
    return len(delimited) >= 2 or len(_NUMBER.findall(passage)) > MAX_PASSAGE_NUMBERS


def _may_change_meaning(original: str, rewrite: str) -> bool:
    return (
        Counter(_NUMBER.findall(original)) != Counter(_NUMBER.findall(rewrite))
        or any(_count(p, original) != _count(p, rewrite) for p in _MEANING_GROUPS.values())
        or any(_count(p, rewrite) > _count(p, original) for p in _CLAIM_GROUPS.values())
        or not 0.6 * len(original) <= len(rewrite) <= 1.4 * len(original) + 30
        or claim_filter.WITHHELD in rewrite
        or fixed_reply(rewrite) is not None
    )


def improve_wording(ai: AIService, passage: str) -> dict:
    """A suggested rewrite of a passage the user typed, or text None. Nothing is saved or inserted anywhere.

    The checks compare words and numbers only. They cannot detect every change of meaning, so the user must
    compare the two texts.
    """
    passage = passage.strip()
    if not passage or len(passage) > MAX_PASSAGE_CHARS:
        raise NotAllowed(f"Give a passage of 1 to {MAX_PASSAGE_CHARS} characters.")
    if _looks_like_data(passage):
        raise NotAllowed("This looks like data. Paste only a short passage of your own writing.")
    if fixed_reply(passage):
        return {"text": None, "provenance": ai.refusal(f"Nothing was sent. {fixed_reply(passage)}")}
    content, provenance = ai.generate(
        schema=RestrictedExplanation, system=WORDING_RULES, messages=[{"role": "user", "content": passage}],
        fallback=lambda: RestrictedExplanation(explanation=WORDING_UNAVAILABLE),
    )
    if provenance["source"] != "live_llm":
        return {"text": None, "provenance": provenance}
    if _may_change_meaning(passage, content["explanation"]):
        return {"text": None, "provenance": ai.refusal(WORDING_DISCARDED)}
    return {"text": content["explanation"], "provenance": provenance}
