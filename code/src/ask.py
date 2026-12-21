"""Ask the assistant a question from the terminal.

    python src/ask.py "C157A2"
    python src/ask.py "The robot keeps dropping parts" --method bm25
    python src/ask.py "C157A2" --plain        # plain LLM, no documents (baseline)
    python src/ask.py                         # interactive mode, type 'q' to quit
"""
import argparse

import config
from generate import answer_plain, answer_rag
from retrieve import METHODS, Retriever


def show(question, retriever, method, plain, k):
    if plain:
        res = answer_plain(question)
    else:
        retriever.last_rewrite = ""
        chunks = retriever.search(question, method, k)
        if retriever.last_rewrite:
            print(f"(searched also for: {retriever.last_rewrite})")
        res = answer_rag(question, chunks)
    print(f"\n{res['answer']}\n")
    if res["sources"]:
        print("Retrieved: " + " | ".join(res["sources"]))
    print(f"({res['seconds']} s, {'refused' if res['refused'] else 'answered'})\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("question", nargs="*")
    p.add_argument("--method", default="rerank", choices=METHODS)
    p.add_argument("--plain", action="store_true", help="plain LLM without documents")
    p.add_argument("--k", type=int, default=config.TOP_K)
    a = p.parse_args()
    retriever = None if a.plain else Retriever(dense=a.method != "bm25")
    if a.question:
        show(" ".join(a.question), retriever, a.method, a.plain, a.k)
        return
    while True:
        q = input("Question (q to quit): ").strip()
        if q.lower() in {"q", "quit", "exit"}:
            break
        if q:
            show(q, retriever, a.method, a.plain, a.k)


if __name__ == "__main__":
    main()
