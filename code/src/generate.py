"""Step 4: answer generation with a local LLM (Ollama).

- RAG answer: the LLM sees only the retrieved chunks, must cite [manual, p. X], or reply "I don't know".
- Plain LLM baseline: same model, no documents (shows the hallucination risk).
"""
import json
import time
import urllib.request

import config

SYSTEM_RAG = f"""You are FactoryDocs Assistant, a support tool for operators of a Universal Robots UR5e with a Robotiq 2F gripper.
Rules:
1. Answer ONLY with information from the SOURCES below. Do not use your own knowledge.
2. After every fact, cite its source as [manual, p. X], copied exactly from the SOURCES.
3. If the SOURCES do not contain the answer, reply exactly: "{config.REFUSAL}." and nothing else.
4. Use only the sources that are about the question. Ignore sources about other topics or other error codes.
5. Write a cause or a step ONLY if a source states it. Never invent causes, checks or steps.
   If the sources explain the problem but give no fix, write: "The manual gives no fix steps for this."
6. Copy settings, values, names and directions exactly as the source says (enable/disable, on/off, numbers, who
   may do it). Never turn an instruction around.
7. If the question has several parts, answer EVERY part, each with its own source. Never assume two devices
   share the same value.
8. Keep it short (max. 120 words). This is a decision aid: never tell the user to skip safety checks.
9. Sources starting with "[Table" are rows of a table: each value belongs to the column name written before it.
10. If a source only names a graph or figure but gives no values, do not guess values: write
   "The values are shown in the figure on p. X."
{{format}}"""

# The answer format depends on the kind of question (decided in code, not by the small LLM):
FORMATS = {
    "code": "Format: Meaning: ... / Cause: ... / Fix steps: 1. 2. 3. (only the steps listed for this exact code).",
    "problem": ("Format: What the manual says: (1-2 sentences about this situation) / What to do: 1. 2. 3. "
                "Only give a cause if a source states it."),
    "question": ("Format: answer the question directly in 1-2 sentences. If the source gives a procedure, "
                 "add the steps as 1. 2. 3. in the same order as the source. Do not add a 'cause'."),
}


def question_kind(question):
    import re
    if re.search(r"\bC\d{1,3}(A\d{1,3})?\b", question, re.I):
        return "code"
    from retrieve import is_problem_description
    return "problem" if is_problem_description(question) else "question"


SYSTEM_PLAIN = """You are a support assistant for operators of a Universal Robots UR5e with a Robotiq 2F gripper.
Answer the question. Structure the answer as: Meaning, Likely cause, Fix steps. Keep it short (max. 120 words)."""


SYSTEM_REWRITE = """You help search the official manuals of a Universal Robots UR5e robot and a Robotiq 2F gripper.
Rewrite the operator's problem as a short search query in the technical language of these manuals:
use the words a manual's section titles or troubleshooting tables would use for this situation.
Keep the device (robot arm, gripper, teach pendant, control box, USB stick ...) and the symptom.
Do NOT add symptoms, codes or topics that are not in the problem. Do not answer it.
Output ONLY the query, at most 12 words, on one line."""


def rewrite_query(question, model=config.LLM_MODEL):
    """Query rewriting for retrieval. Returns '' if the model output is unusable."""
    try:
        text, _ = call_ollama(SYSTEM_REWRITE, question, model)
    except (SystemExit, Exception):          # Ollama not running: search with the original question only
        return ""
    text = text.strip().strip('"').splitlines()[0] if text.strip() else ""
    return text if 2 <= len(text.split()) <= 25 else ""


SYSTEM_HYDE = """You write passages of the official manuals of a Universal Robots UR5e robot and a Robotiq 2F gripper
(user manual, service handbook, error code directory, gripper manual).
The operator describes a problem. Write the short manual passage that would deal with this situation:
use the technical terms, the likely cause and the steps, in the style of a technical manual.
If you are not sure, still write your best guess. At most 80 words. Output ONLY the passage."""


def hyde_passage(question, model=config.LLM_MODEL):
    """HyDE (Hypothetical Document Embeddings, Gao et al. 2022): the LLM writes a FAKE manual passage
    for the problem. It is used only for searching, never shown as an answer. Returns '' on failure."""
    try:
        text, _ = call_ollama(SYSTEM_HYDE, question, model, num_predict=160)
    except (SystemExit, Exception):          # Ollama not running: search with the original question only
        return ""
    text = " ".join(text.split())
    return text if len(text.split()) >= 5 else ""


def format_sources(chunks):
    return "\n\n".join(f"[{c['doc']}, p. {c['page']}]\n{c['text']}" for c in chunks)


def unsupported_numbers(answer, chunks):
    """Safety net that does not depend on the LLM obeying: every number in the answer must also appear in the
    retrieved source texts (incl. table chunks). Numbers that do not are returned, so the app can warn.
    Ignored: page citations [..., p. 12], step numbers '1.', letters '(A)', error codes C12A3."""
    import re
    norm = lambda x: x.replace(",", ".").rstrip(".")
    text = re.sub(r"\[[^\]]*\]", " ", answer)                    # citations
    text = re.sub(r"\bp\.\s*\d+", " ", text)                       # p. 192
    text = re.sub(r"\bC\d+(A\d+)?\b", " ", text, flags=re.I)        # error codes
    text = re.sub(r"(^|\s)\d{1,2}[.)](?=\s)", " ", text)            # step numbering
    found = {norm(n) for n in re.findall(r"(?<![\w.])\d+(?:[.,]\d+)?", text)}
    source = " ".join(c["text"] for c in chunks)
    known = {norm(n) for n in re.findall(r"\d+(?:[.,]\d+)?", source)}
    return sorted(n for n in found if n not in known)


def call_ollama(system, user, model=config.LLM_MODEL, num_predict=400):
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "stream": False,
        "options": {"temperature": config.TEMPERATURE, "num_ctx": 4096, "num_predict": num_predict},
    }).encode()
    req = urllib.request.Request(config.OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # Ollama is local: skip proxies
        with opener.open(req, timeout=300) as resp:
            text = json.loads(resp.read())["message"]["content"].strip()
    except OSError as e:
        raise SystemExit(f"Cannot reach Ollama at {config.OLLAMA_URL}. Is it running? (`ollama serve`)\n{e}")
    return text, round(time.time() - t0, 2)


def is_refusal(answer):
    return answer.lower().lstrip('"').startswith(config.REFUSAL.lower())


def answer_rag(question, chunks, model=config.LLM_MODEL):
    user = f"SOURCES:\n{format_sources(chunks)}\n\nQUESTION: {question}"
    system = SYSTEM_RAG.replace("{format}", FORMATS[question_kind(question)])
    text, seconds = call_ollama(system, user, model)
    return {"answer": text, "seconds": seconds, "refused": is_refusal(text),
            "unsupported_numbers": unsupported_numbers(text, chunks),
            "sources": [f"{c['doc']}, p. {c['page']}" + (" (table)" if c.get("table") else "") for c in chunks]}


def answer_plain(question, model=config.LLM_MODEL):
    text, seconds = call_ollama(SYSTEM_PLAIN, question, model)
    return {"answer": text, "seconds": seconds, "refused": is_refusal(text), "sources": []}
