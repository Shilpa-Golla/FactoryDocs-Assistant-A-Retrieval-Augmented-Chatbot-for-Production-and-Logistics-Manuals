"""Step 5: evaluation on the test set (data/test_set.csv).

Retrieval only (fast, no LLM needed):
    python src/evaluate.py
    -> hit rate@5 for bm25, dense, hybrid, routed and rerank, per question type

New held-out questions (never used for tuning):
    python src/evaluate.py --test data/test_set_new.csv --llm

With answers from the LLM (needs Ollama running):
    python src/evaluate.py --llm
    -> also runs plain LLM + RAG (retrieval: --method, default rerank) on every question, measures time and refusals,
       and writes all answers to results/answers.csv for manual scoring (1 / 0.5 / 0)

Test set format: expected = "manual name:page" items separated by ';' (empty = unanswerable).
"""
import argparse
import csv
import statistics
from collections import defaultdict

import config
from retrieve import METHODS, Retriever


def load_test_set(path=None):
    with open(path or config.TEST_SET, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["targets"] = {(d.strip(), int(p)) for d, p in
                        (item.rsplit(":", 1) for item in r["expected"].split(";") if item.strip())}
    return rows


def is_hit(chunks, targets):
    return any((c["doc"], p) in targets for c in chunks for p in c.get("pages", [c["page"]]))


def evaluate_retrieval(retriever, rows, k):
    per_q = []
    for r in rows:
        if not r["targets"]:
            continue
        rec = {"id": r["id"], "type": r["type"], "question": r["question"]}
        for m in METHODS:
            chunks = retriever.search(r["question"], m, k)
            rec[m] = int(is_hit(chunks, r["targets"]))
            rec[m + "_top"] = " | ".join(f"{c['doc']}, p. {c['page']}" for c in chunks)
        per_q.append(rec)
    return per_q


def print_table(per_q, k):
    groups = defaultdict(list)
    for r in per_q:
        groups[r["type"]].append(r)
    groups["ALL"] = per_q
    print(f"\nRetrieval hit rate@{k} (share of questions with a correct page in the top {k})")
    w = {m: max(9, len(m) + 2) for m in METHODS}
    print(f"{'type':<12}{'n':>4}" + "".join(f"{m:>{w[m]}}" for m in METHODS))
    for t, rs in groups.items():
        print(f"{t:<12}{len(rs):>4}" + "".join(f"{100 * sum(r[m] for r in rs) / len(rs):>{w[m] - 1}.0f}%" for m in METHODS))


def evaluate_llm(retriever, rows, k, method):
    from generate import answer_plain, answer_rag
    out = []
    for r in rows:
        retriever.last_rewrite = ""
        chunks = retriever.search(r["question"], method, k)
        rag, plain = answer_rag(r["question"], chunks), answer_plain(r["question"])
        out.append({"id": r["id"], "type": r["type"], "question": r["question"], "expected": r["expected"],
                    "rag_answer": rag["answer"], "rag_seconds": rag["seconds"], "rag_refused": int(rag["refused"]),
                    "rag_sources": " | ".join(rag["sources"]), "rewritten_query": retriever.last_rewrite,
                    "unsupported_numbers": " ".join(rag.get("unsupported_numbers", [])),
                    "plain_answer": plain["answer"], "plain_seconds": plain["seconds"],
                    "rag_score": "", "plain_score": ""})   # fill scores by hand: 1 / 0.5 / 0
        print(f"{r['id']}: {rag['seconds']} s, {'refused' if rag['refused'] else 'answered'}")
    unans = [o for o in out if o["type"] == "unanswerable"]
    ans = [o for o in out if o["type"] != "unanswerable"]
    print(f"\nMedian RAG response time: {statistics.median(o['rag_seconds'] for o in out):.1f} s")
    if unans:
        print(f"Correct refusals on unanswerable questions: {sum(o['rag_refused'] for o in unans)}/{len(unans)}")
    if ans:
        print(f"False refusals on answerable questions: {sum(o['rag_refused'] for o in ans)}/{len(ans)}")
    return out


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"saved {path}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--llm", action="store_true", help="also generate answers with Ollama")
    p.add_argument("--k", type=int, default=config.TOP_K)
    p.add_argument("--method", default="rerank", choices=METHODS, help="retrieval used for --llm answers")
    p.add_argument("--type", default=None, help="only this question type, e.g. problem")
    p.add_argument("--test", default=None, help="test set CSV, e.g. data/test_set_new.csv (default: data/test_set.csv)")
    a = p.parse_args()
    config.RESULTS_DIR.mkdir(exist_ok=True)
    retriever, rows = Retriever(), load_test_set(a.test)
    tag = "" if not a.test else "_" + __import__("pathlib").Path(a.test).stem
    if a.type:
        rows = [r for r in rows if r["type"] == a.type]
        tag += "_" + a.type
    per_q = evaluate_retrieval(retriever, rows, a.k)
    print_table(per_q, a.k)
    if a.type:
        print("\nPer question (1 = right page in top %d, 0 = missed):" % a.k)
        print(f"{'id':<6}{'smart':>7}{'hyde':>6}")
        for r in per_q:
            print(f"{r['id']:<6}{r['smart']:>7}{r['hyde']:>6}")
    write_csv(config.RESULTS_DIR / f"retrieval_k{a.k}{tag}.csv", per_q)
    if a.llm:
        write_csv(config.RESULTS_DIR / f"answers{tag}.csv", evaluate_llm(retriever, rows, a.k, a.method))


if __name__ == "__main__":
    main()
