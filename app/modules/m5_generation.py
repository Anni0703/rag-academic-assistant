"""
MODULE 5 - LLM-Based Response Generation
========================================
Combines the retrieved context (Module 4) with the student's question in a
grounded prompt, sends it to the LLM through LangChain, and returns a
natural-language answer with numbered citations [1], [2] ... that point to
the source passages.

LLM providers: Groq, Google Gemini, OpenAI, or a local Ollama model. All of
them speak the OpenAI-compatible API, so LangChain's ChatOpenAI class is used
for every provider; only the URL / model name in `.env` changes.

If no LLM is configured (or the LLM call fails) the module falls back to an
"extractive" answer that shows the most relevant passages, so the assistant
never invents an answer and the demo keeps working offline.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app import config
from app.modules.m4_retrieval import RetrievedChunk

log = logging.getLogger(__name__)

NOT_FOUND_MESSAGE = (
    "I couldn't find information about this in the academic knowledge base. "
    "It may not have been uploaded yet. Please check with your department office "
    "or faculty coordinator for an official answer."
)

SYSTEM_PROMPT = """You are the Academic Query Assistant of {institution}. You help students, \
faculty and staff with questions about syllabi, examination rules, academic calendars, \
notices and academic regulations.

Rules you must follow:
1. Answer ONLY from the numbered context passages provided in the user's message. \
Do not use outside knowledge, and never invent dates, numbers, rules or names.
2. If the passages do not contain the answer, reply exactly: "{not_found}"
3. If the passages only partly answer the question, give what they say and state clearly \
what is not covered.
4. Cite the passages you used with their numbers in plain square brackets, e.g. [1] or [2][3], \
placed right after the sentence they support. Do not use any other citation style.
5. Be concise and student-friendly. Use short paragraphs or bullet points; use a small \
table only when comparing several items.
6. You are not an authority: for decisions that need an official (exceptions, appeals, \
personal cases), advise the student to contact the relevant office."""

USER_PROMPT = """Context passages from the academic knowledge base:

{context}

---
Student's question: {question}

Answer using only the passages above, with citations."""


@dataclass
class GenerationResult:
    answer: str
    mode: str            # "llm" | "extractive"
    model: str | None = None
    warning: str | None = None


# --------------------------------------------------------------------------
# LLM client (LangChain)
# --------------------------------------------------------------------------
_llm = None
_llm_signature = None


def llm_settings() -> dict:
    """Resolve provider preset + .env overrides into the final settings."""
    provider = config.LLM_PROVIDER
    preset = config.PROVIDER_PRESETS.get(provider, {})
    return {
        "provider": provider,
        "model": config.LLM_MODEL or preset.get("model", ""),
        "base_url": config.LLM_BASE_URL or preset.get("base_url"),
        "needs_key": preset.get("needs_key", True),
        "has_key": bool(config.LLM_API_KEY),
    }


def llm_status() -> dict:
    s = llm_settings()
    if s["provider"] in ("", "none"):
        ready, reason = False, "No LLM configured (LLM_PROVIDER=none): showing source passages only."
    elif s["provider"] not in config.PROVIDER_PRESETS and not s["base_url"]:
        ready, reason = False, f"Unknown LLM_PROVIDER '{s['provider']}'."
    elif s["needs_key"] and not s["has_key"]:
        ready, reason = False, f"LLM_API_KEY is empty for provider '{s['provider']}': showing source passages only."
    else:
        ready, reason = True, None
    return {"provider": s["provider"], "model": s["model"], "ready": ready, "reason": reason}


def reasoning_options(provider: str, model: str) -> dict:
    """Extra request fields for reasoning models, so their thinking stays short and hidden.

    Groq's gpt-oss models return reasoning in a separate field (dropped here with
    include_reasoning=false); its Qwen 3 models take reasoning_format=hidden instead.
    """
    m = model.lower()
    effort = config.LLM_REASONING_EFFORT
    if "gpt-oss" in m:
        opts = {"reasoning_effort": effort} if effort in {"low", "medium", "high"} else {}
        if provider == "groq":
            opts["include_reasoning"] = False
        return opts
    if provider == "groq" and "qwen3" in m:
        return {"reasoning_format": "hidden"}
    return {}


def get_llm():
    """Create (once) and return the LangChain chat model, or None if not configured."""
    global _llm, _llm_signature
    status = llm_status()
    if not status["ready"]:
        return None
    s = llm_settings()
    signature = (s["provider"], s["model"], s["base_url"])
    if _llm is None or signature != _llm_signature:
        from langchain_openai import ChatOpenAI

        _llm = ChatOpenAI(
            model=s["model"],
            base_url=s["base_url"],
            api_key=config.LLM_API_KEY or "not-needed",   # Ollama ignores the key
            temperature=config.LLM_TEMPERATURE,
            max_tokens=config.LLM_MAX_TOKENS,
            timeout=config.LLM_TIMEOUT,
            max_retries=1,
            extra_body=reasoning_options(s["provider"], s["model"]) or None,
        )
        _llm_signature = signature
    return _llm


# --------------------------------------------------------------------------
# Prompt construction (context augmentation)
# --------------------------------------------------------------------------
def source_label(chunk: RetrievedChunk) -> str:
    return f"{chunk.title}" + (f", page {chunk.page}" if chunk.page else "")


def format_context(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for i, ch in enumerate(chunks, start=1):
        blocks.append(f"[{i}] Source: {source_label(ch)} (category: {ch.category})\n{ch.text}")
    return "\n\n".join(blocks)


def build_messages(question: str, chunks: list[RetrievedChunk], history: list[dict] | None):
    messages = [
        SystemMessage(
            content=SYSTEM_PROMPT.format(
                institution=config.INSTITUTION_NAME, not_found=NOT_FOUND_MESSAGE
            )
        )
    ]
    # Last two exchanges give the model conversational context for follow-ups.
    for m in (history or [])[-4:]:
        content = (m.get("content") or "")[:800]
        if not content:
            continue
        if m.get("role") == "user":
            messages.append(HumanMessage(content=content))
        elif m.get("role") == "assistant":
            messages.append(AIMessage(content=content))
    messages.append(
        HumanMessage(content=USER_PROMPT.format(context=format_context(chunks), question=question))
    )
    return messages


# --------------------------------------------------------------------------
# Answer generation
# --------------------------------------------------------------------------
def extractive_answer(chunks: list[RetrievedChunk], note: str | None = None) -> str:
    """Fallback when no LLM is available: show the best passages verbatim."""
    lines = []
    if note:
        lines.append(f"_{note}_\n")
    lines.append("Here are the most relevant passages from the knowledge base:\n")
    for i, ch in enumerate(chunks[:3], start=1):
        snippet = ch.text if len(ch.text) <= 600 else ch.text[:600].rsplit(" ", 1)[0] + " …"
        lines.append(f"**{source_label(ch)}** [{i}]\n\n> {snippet.replace(chr(10), chr(10) + '> ')}\n")
    return "\n".join(lines)


def _clean_llm_output(text: str) -> str:
    # Some open models wrap their reasoning in <think> tags; never show it to students.
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    return normalise_citations(text).strip()


def normalise_citations(text: str) -> str:
    """gpt-oss writes citations as 【1】 or 【1†source】; the app expects [1]."""
    text = re.sub(r"【\s*(\d{1,2})[^】]*】", r"[\1]", text)
    text = re.sub(r"［\s*(\d{1,2})\s*］", r"[\1]", text)
    return re.sub(r"\[(\d{1,2})\s*,\s*(\d{1,2})\]", r"[\1][\2]", text)


def generate_answer(
    question: str, chunks: list[RetrievedChunk], history: list[dict] | None = None
) -> GenerationResult:
    llm = get_llm()
    status = llm_status()
    if llm is None:
        return GenerationResult(
            answer=extractive_answer(chunks), mode="extractive", warning=status["reason"]
        )
    try:
        response = llm.invoke(build_messages(question, chunks, history))
        answer = _clean_llm_output(response.content if isinstance(response.content, str)
                                   else str(response.content))
        if not answer:
            raise ValueError("The LLM returned an empty answer.")
        return GenerationResult(answer=answer, mode="llm", model=status["model"])
    except Exception as exc:  # noqa: BLE001 - network/API errors must not break the app
        log.warning("LLM call failed: %s", exc)
        short = str(exc).split("\n")[0][:200]
        return GenerationResult(
            answer=extractive_answer(chunks, note="The language model is unavailable right now."),
            mode="extractive",
            warning=f"LLM error: {short}",
        )


def cited_numbers(answer: str) -> set[int]:
    return {int(n) for n in re.findall(r"\[(\d{1,2})\]", answer)}
