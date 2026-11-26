"""Project-aware research assistant, with a small offline reference for common questions."""

import re

from . import integrity
from .ai_schemas import AssistantReply
from .ai_service import BASE_RULES, AIService, data_block
from .context_service import compact

SYSTEM = BASE_RULES + """

Task: answer the user's question about methodology, statistics, terminology, data interpretation,
research organisation or scientific writing.
- Use the project context when it is relevant and refer to its actual values.
- Be concise (usually under 200 words) and explain your reasoning. Plain text; short lists are fine.
- If the answer is not determined by the context and your general knowledge, say what is missing.
- Quote values about the user's data exactly as given in the context. If a value is not there, say it has
  not been calculated instead of estimating it.
- follow_up_questions: up to three short questions the researcher could usefully ask next."""

# (keywords, answer) — general textbook concepts only
KNOWLEDGE = [
    (("mean", "average", "median"), "The mean is the sum divided by the count and is pulled by extreme values. The median is the middle value of the sorted data and resists them. A large gap between the two suggests skew or unusual values, so look at a histogram."),
    (("standard deviation", "std", "spread", "variance"), "Standard deviation measures how far values typically lie from the mean, in the data's own units. LabMate uses the sample formula (divides by n − 1). On data with a strong trend, it mostly reflects the trend and not measurement noise."),
    (("correlation", "pearson", "spearman", "causation", "cause"), "Pearson r measures linear association (−1 to 1); Spearman ρ measures monotonic association using ranks. Neither shows that one variable causes the other: a third factor, reverse causation or coincidence can produce it. Causal claims need controlled manipulation and controls."),
    (("outlier", "iqr", "quartile"), "LabMate flags values below Q1 − 1.5×IQR or above Q3 + 1.5×IQR (Tukey fences). A flag is a prompt to check the record, not permission to delete it. Remove a point only with a documented reason, and report results with and without it."),
    (("r squared", "r2", "r²", "r-squared", "slope", "regression", "trend", "linear fit"), "The slope is the fitted change in Y per unit of X. R² is the fraction of Y's variation that the straight line accounts for. A high R² does not prove the relationship is linear: a gentle curve can also score high. Check the points against the line."),
    (("p-value", "p value", "significance", "significant", "hypothesis test"), "A p-value is the probability of results at least this extreme if a specified null hypothesis and the test's assumptions were true. It is not the probability the hypothesis is true. LabMate does not run significance tests, so do not report significance from its output."),
    (("independent variable", "dependent variable", "controlled", "control group", "variables"), "The independent variable is what you deliberately change or track; the dependent variable is what you measure in response; controlled variables are held constant so they cannot explain the result."),
    (("residual", "residual plot"), "A residual is the actual value minus the model's prediction. If a model captured the pattern, residuals should scatter around zero without structure. Long runs on one side, curves or a changing spread suggest something is missing. Patternless residuals do not prove the model or the experiment is right."),
    (("exponential", "decay", "half-life", "time constant"), "LabMate's decay model is y = C + A·exp(−k·(x − x0)): C is the level approached, A the starting height above it and k the decay rate. The half-life, ln 2 / k, is the x distance in which the remaining difference from C halves. A good fit over a short range says little about C or about behaviour outside the data."),
    (("rmse", "aic", "aicc", "compare models", "model comparison", "better model"), "RMSE is the typical size of a model's error in the units of y. A model with more parameters can lower it just by being more flexible. AICc penalises extra parameters; only differences between models fitted to the same rows mean anything, under assumptions about the errors. No diagnostic shows a model is true."),
    (("confidence interval", "uncertainty interval", "standard error"), "A 95% confidence interval comes from a method that would cover the true value in about 95% of repeated samples if its assumptions held. LabMate's intervals assume the fitted form and independent, constant-variance errors. Overlap between two intervals is not a test of their difference."),
    (("rate of change", "cooling rate", "early and late", "interval rate"), "An average rate is the fitted slope within a stated x interval, in y units per x unit. Define the intervals from your research question before looking at results. LabMate describes the two rates and does not test whether they differ."),
    (("limitation", "limitations"), "State limitations specifically: how precise the instruments were, how many independent repeats there are, which conditions were not controlled, and the range your data cover. LabMate's calculations describe one dataset and include no significance test."),
    (("improve", "improvement"), "Useful improvements usually are: independent repeats, a control or comparison condition, recorded instrument resolution and calibration, controlled surroundings, and deciding beforehand what result would count against your hypothesis."),
    (("investigate next", "next experiment", "further research"), "A good next step tests the explanation you currently favour in a way that could fail: change one factor on purpose, repeat the run independently, and widen or refine the measured range where the model fits worst."),
    (("hypothesis",), "A useful hypothesis is testable and falsifiable: “If [change], then [measurable effect], because [reason].” Decide before collecting data what result would count against it."),
    (("replicate", "repeat", "repeated", "reproducible", "reproducibility", "sample size"), "Independent repeats show how much results vary between runs. One run with many time points is not the same as many independent runs. Plan at least three repeats, more when the spread is large."),
    (("error", "uncertainty", "accuracy", "precision", "calibrate", "calibration"), "Systematic error shifts results consistently (e.g. calibration offset) and repetition does not remove it. Random error scatters results and averaging repeats reduces it. Accuracy is closeness to the true value; precision is consistency."),
    (("report", "abstract", "discussion", "conclusion", "write", "writing"), "A clear report separates what you did (Methods), what you observed and calculated (Results) and what you think it means (Discussion). State limitations specifically, and do not let the conclusion claim more than the results show."),
]

_ABOUT_DATA = re.compile(
    r"\b(?:my|our|this|these)\s+(?:\w+\s+)?(?:data|dataset|results?|analysis|trend|experiment|hypothesis|project|study"
    r"|models?|residuals?|patterns?)\b|\bwhy does the (?:exponential|linear)\b|\binvestigate next\b|\bimprove the experiment\b",
    re.IGNORECASE,
)


def _project_summary(context: dict) -> str:
    project = context["project"]
    lines = [f"Project: {project['title']}"]
    lines.append(f"Research question: {project['research_question'] or 'not recorded yet'}")
    lines.append(f"Hypothesis: {project['hypothesis'] or 'not recorded yet'}")
    analysis = context.get("latest_analysis")
    if not analysis:
        lines.append("No analysis has been run yet. Upload a CSV in the Data tab and run the analysis.")
        return "\n".join(lines)
    label = " (SIMULATED sample data)" if analysis["is_simulated_sample_data"] else ""
    lines.append(f"Latest analysis: {analysis['dataset']}{label}, {analysis['row_count']} rows.")
    trend = analysis.get("linear_trend")
    if trend and trend.get("available"):
        lines.append(
            f"Linear fit of {trend['y']} vs {trend['x']}: slope {trend['slope']:.4g}, "
            f"R² {trend['r_squared'] if trend['r_squared'] is None else format(trend['r_squared'], '.4g')}."
        )
        lines.extend(trend.get("notes", []))
    lines.extend(_model_lines(analysis.get("model_results")))
    lines.extend(analysis["data_quality_issues"][:5])
    return "\n".join(lines)


def _model_lines(models: dict | None) -> list[str]:
    if not models or not models.get("linear"):
        return []
    lines = []
    exponential = models["exponential"]
    if exponential["available"]:
        lines.append(
            f"On these rows the typical error (RMSE) is {models['linear']['rmse']:.4g} for the straight line and "
            f"{exponential['rmse']:.4g} for exponential decay. A smaller error describes these rows more closely; "
            "it does not explain why, and it does not show that either model is correct."
        )
    else:
        lines.append(f"No exponential fit: {exponential['reason']}")
    for name, flags in models["residual_pattern_flags"].items():
        if isinstance(flags, list):
            lines.append(f"{name.title()} residuals: " + (" ".join(flags) if flags else "no pattern was flagged."))
    rates = models["early_late_rates"]
    if rates["available"]:
        lines.extend(rates["statements"][:2])
        lines.append("No test of the rate difference was performed.")
    return lines


# "What does R squared mean?" asks about R squared, not about the arithmetic mean.
_WHAT_DOES_X_MEAN = re.compile(r"\b(?:what\s+)?(?:do|does)\b(.+?)\bmeans?\b", re.IGNORECASE)
MAX_ANSWER = 5900


def match_topics(question: str, limit: int = 2) -> list[str]:
    q = _WHAT_DOES_X_MEAN.sub(r"\1", question.lower()).replace("by means of", " ")
    scored = []
    for order, (keys, text) in enumerate(KNOWLEDGE):
        hits = [k for k in keys if re.search(rf"(?<!\w){re.escape(k)}(?:s|es)?(?!\w)", q)]
        if hits:
            scored.append((-max(map(len, hits)), order, text))  # most specific keyword first
    return [text for _, _, text in sorted(scored)[:limit]]


def offline_answer(question: str, context: dict) -> AssistantReply:
    parts = match_topics(question)
    if _ABOUT_DATA.search(question) or not parts:
        if not parts:
            parts.append(
                "Offline mode has no prepared answer for that question. It covers basic statistics, variables, "
                "outliers, correlation, errors and report writing. Configure a live AI provider for open questions."
            )
        recorded = "\n".join(f"- {line}" for line in _project_summary(context).split("\n") if line.strip())
        parts.append("Here is what is recorded for your project:\n\n" + recorded)
    answer = "\n\n".join(parts)
    if len(answer) > MAX_ANSWER:
        answer = answer[:MAX_ANSWER] + "…"
    return AssistantReply(answer=answer, follow_up_questions=offline_follow_ups(question, context))


_FOLLOW_UPS = [
    "What is a residual plot?",
    "What is the difference between correlation and causation?",
    "How should I handle outliers?",
    "How do systematic and random errors differ?",
    "What does a confidence interval mean?",
]


def offline_follow_ups(question: str, context: dict) -> list[str]:
    options = (["What does my data show so far?"] if context.get("latest_analysis") else []) + _FOLLOW_UPS
    asked = set(match_topics(question))
    return [
        option for option in options
        if option.lower() != question.strip().lower() and not asked & set(match_topics(option, 1))
    ][:2]


MAX_HISTORY_CHARS = 16_000


def trim_history(turns: list[dict], limit: int = MAX_HISTORY_CHARS) -> list[dict]:
    """Keeps the newest turns within a total size budget; the history must start with a user turn."""
    kept: list[dict] = []
    total = 0
    for turn in reversed(turns):
        total += len(turn["content"])
        if total > limit:
            break
        kept.append(turn)
    kept.reverse()
    while kept and kept[0]["role"] != "user":
        kept.pop(0)
    return kept


def ask(ai: AIService, context: dict, message: str, history: list[dict]) -> tuple[dict, dict]:
    turns = trim_history([dict(m) for m in history])
    turns.append({"role": "user", "content": message})
    # Project text is untrusted, so it is sent as user data and never placed in the system prompt.
    # It is attached to the first user turn, ahead of the question.
    payload = data_block(compact(context))
    first = turns[0]
    sent = [first | {"content": f"Project information:\n{payload}\n\nQuestion: {first['content']}"}, *turns[1:]]
    content, provenance = ai.generate(
        schema=AssistantReply,
        system=SYSTEM,
        messages=sent,
        fallback=lambda: offline_answer(message, context),
    )
    if provenance["source"] == "live_llm":
        # Every answer is checked. Example numbers in general explanations may be flagged: that is the safer error.
        # Earlier AI answers are deliberately excluded, so an invented value cannot vouch for itself later.
        grounding = {
            "context": context,
            "question": message,
            "user_turns": [m["content"] for m in history if m["role"] == "user"],
        }
        provenance["warnings"] = integrity.screen(content, grounding)
    return content, provenance
