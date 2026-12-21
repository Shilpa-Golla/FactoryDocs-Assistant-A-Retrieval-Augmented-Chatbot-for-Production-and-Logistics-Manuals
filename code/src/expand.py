"""Doc2query (document expansion, Nogueira et al. 2019): the LLM reads every manual chunk once and writes
DOC2QUERY_N short problems/questions a factory worker might have, in everyday words. They are stored in
data/processed/queries.jsonl and added to the chunk for SEARCHING only (the answer still uses the real manual text).
This closes the gap between worker words ("finger pads", "move to another hall") and manual words
("fingertips", "transport").

Error-code chunks are skipped: workers find them by the code itself (search hit rate 100%).

Run once (Ollama must be running, takes ~30-60 min, can be stopped with Ctrl+C and restarted - it continues):
    python src/expand.py
Then rebuild the index:
    python src/retrieve.py --build
Look at 8 random chunks without saving anything:
    python src/expand.py --preview 8
"""
import argparse
import json
import time

import config
from generate import call_ollama
from retrieve import QUERIES_FILE, chunk_key

SYSTEM_D2Q = f"""You read a passage from the manual of a Universal Robots UR5e robot arm or a Robotiq 2F gripper.
Write {config.DOC2QUERY_N} different short problems or questions that a factory worker could have, which this passage answers.
Write like a worker without technical training: everyday words, not the technical words of the manual.
Describe what the worker sees or wants (for example "the robot ...", "the gripper ...", "I want to ...").
One per line, no numbering, no extra text. At most 15 words each.
If the passage has no practical information for a worker (title page, copyright, table of contents, revision history,
legal text, certificates, declarations), output only the word NONE."""


def make_queries(chunk):
    text, _ = call_ollama(SYSTEM_D2Q, f"Manual: {chunk['doc']}\nPassage:\n{chunk['text']}", num_predict=150)
    if text.strip().upper().startswith("NONE"):
        return []
    lines = [l.strip(" -*•\t0123456789.)\"") for l in text.splitlines()]
    return [l for l in lines if 3 <= len(l.split()) <= 25][:config.DOC2QUERY_N]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=0, help="only this many new chunks")
    p.add_argument("--preview", type=int, default=0, help="show questions for N random chunks, save nothing")
    a = p.parse_args()
    with open(config.PROCESSED_DIR / "chunks.jsonl", encoding="utf-8") as f:
        chunks = [json.loads(line) for line in f]
    todo = [c for c in chunks if c["doc"] != config.EC_NAME]
    if a.preview:
        import random
        for c in random.Random(1).sample(todo, a.preview):
            print(f"\n{c['doc']}, p. {c['page']}: {' '.join(c['text'].split())[:150]}...")
            for q in make_queries(c) or ["(NONE - no practical content)"]:
                print("   ->", q)
        return
    out = config.PROCESSED_DIR / QUERIES_FILE
    from retrieve import load_queries
    done = set(load_queries())           # includes questions already written for the 4-manual set
    todo = [c for c in todo if chunk_key(c) not in done]
    if a.limit:
        todo = todo[:a.limit]
    print(f"{len(done)} chunks already done, {len(todo)} to do")
    t0 = time.time()
    with open(out, "a", encoding="utf-8") as f:
        for n, c in enumerate(todo, 1):
            qs = make_queries(c)
            f.write(json.dumps({"key": chunk_key(c), "doc": c["doc"], "page": c["page"], "queries": qs}) + "\n")
            f.flush()
            left = (time.time() - t0) / n * (len(todo) - n) / 60
            print(f"[{n}/{len(todo)}] {c['doc']}, p. {c['page']}: {' | '.join(qs)[:110]}   (~{left:.0f} min left)")
    print(f"saved {out}. Now run: python src/retrieve.py --build")


if __name__ == "__main__":
    main()
