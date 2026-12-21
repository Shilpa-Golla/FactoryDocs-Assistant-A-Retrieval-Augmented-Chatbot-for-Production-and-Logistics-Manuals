"""Step 2+3: indexing and retrieval.

- bm25:   keyword search (rank-bm25). Codes like C157A2 stay one token; stop words are kept.
- dense:  sentence embeddings (config.EMBED_MODEL) + FAISS (inner product on normalised vectors = cosine).
- hybrid: Reciprocal Rank Fusion (RRF) of the BM25 and dense rankings, both weighted equally.
- routed: weighted RRF. Question contains an error code -> trust BM25 more; otherwise trust dense more.
- rerank: take the top RERANK_CANDIDATES of "routed" and re-sort them with a cross-encoder,
          which reads the question and each chunk together (more accurate, a bit slower).
- multi:  query decomposition. A question with several parts ("... and ...") is split, every part is
          searched with rerank, and the results take turns, so each part gets its own chunks.
- rewrite: multi + query rewriting by the LLM (worker words -> manual words) for questions without an
          error code, and at most MAX_EC_NO_CODE error-code chunks in the top k for such questions.
- rewrite_only: multi + query rewriting only.   limit_only: multi + error-code limit only.
- smart:  query rewriting ONLY for problem descriptions (no code, not a question); everything else = multi.
- combo:  problem descriptions -> hybrid (no reranker, no rewrite); everything else -> smart.
          Reason: on 100 problem questions hybrid was best (77%), but smart is better for codes and multi-part questions.
- hyde:   like smart, but instead of a short rewrite the LLM writes a FAKE manual passage for the problem
          (HyDE, Gao et al. 2022) and the search looks for real pages similar to it. Problem descriptions only.
- doc2query (config.DOC2QUERY): every manual chunk also carries 3 worker-style questions written once by the LLM
  (src/expand.py). They are searched together with the chunk text, in all methods.
- routed, rerank, multi and the rewrite variants also apply "code first": chunks with exactly the error code named in the
  question are always put on top (the cross-encoder may otherwise prefer longer, similar chunks).

Build the indexes once:  python src/retrieve.py --build
Try a search:            python src/retrieve.py "C157A2"
"""
import json
import os
import re
import sys

# macOS: torch and faiss each ship OpenMP; without this the program can crash with "OMP: Error #15"
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import numpy as np  # noqa: E402
from rank_bm25 import BM25Okapi  # noqa: E402

import config  # noqa: E402

CODE = re.compile(r"^c\d+a\d+$")
HAS_CODE = re.compile(r"\bC\d{1,3}(A\d{1,3})?\b", re.I)   # e.g. C157, C157A2, C50A100
METHODS = ["bm25", "dense", "hybrid", "routed", "rerank", "multi", "rewrite", "rewrite_only", "limit_only", "smart", "hyde", "combo"]
QUESTION_START = re.compile(r"^(how|what|when|which|where|who|why|can|could|is|are|does|do|should|will|would)\b", re.I)
VAGUE_PART = re.compile(r"^(how|what|why|where|when)( do| can| should)?( i| you| we)? (fix|do|check|solve)( it| this| that)?$", re.I)
# split only where 'and' starts a new question or a new action, not inside a list ("payload and center of gravity")
SPLIT_AT = re.compile(r"\s+and\s+(?=(how|what|which|where|when|why|who|is|are|does|do|can|release|reset|"
                      r"replace|install|remove|clean|check|set|connect)\b)|;", re.I)


def is_problem_description(query):
    q = query.strip()
    return not HAS_CODE.search(q) and not q.endswith("?") and not QUESTION_START.match(q)


def split_question(query):
    """'What is the max payload of the UR5e and how heavy is the 2F-85?' -> 2 parts.
    No split for error-code questions, problem descriptions, or when a part is too short or vague ('how do I fix it')."""
    if HAS_CODE.search(query) or is_problem_description(query):
        return [query]      # a problem description is ONE situation ("loose and do not spring back"): never split
    parts = [p.strip(" ?.,") for p in SPLIT_AT.split(query) if p and p.strip(" ?.,") and not
             re.fullmatch(r"how|what|which|where|when|why|who|is|are|does|do|can|release|reset|replace|install|"
                          r"remove|clean|check|set|connect", p.strip(), re.I)]
    if len(parts) < 2 or any(len(p.split()) < 3 or VAGUE_PART.match(p) for p in parts):
        return [query]
    return parts


def tokenize(text):
    """Lower-case words and numbers. 'C157A2' -> ['c157a2', 'c157'] so a search for 'C157' also matches."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    extra = [re.match(r"c\d+", t).group(0) for t in tokens if CODE.match(t)]
    return tokens + extra


QUERIES_FILE = "queries.jsonl"   # written by expand.py


def chunk_key(chunk):
    """Stable key of a chunk (same text -> same key), so the saved questions still fit after a re-run of extract.py."""
    import hashlib
    return hashlib.md5(f"{chunk['doc']}|{chunk['page']}|{chunk['text']}".encode()).hexdigest()


def load_queries():
    """Worker questions by chunk key. Also reads the 4-manual folder, so questions already written for the
    same chunk text are reused (no new LLM run needed when the scope changes)."""
    out = {}
    for folder in dict.fromkeys([config.PROCESSED_DIR_ALL, config.PROCESSED_DIR]):
        path = folder / QUERIES_FILE
        if path.exists():
            with open(path, encoding="utf-8") as f:
                out.update({r["key"]: r["queries"] for r in map(json.loads, f)})
    return out


def load_chunks():
    with open(config.PROCESSED_DIR / "chunks.jsonl", encoding="utf-8") as f:
        chunks = [json.loads(line) for line in f]
    if config.DOC2QUERY:
        queries = load_queries()
        for c in chunks:
            if chunk_key(c) in queries:
                c["queries"] = queries[chunk_key(c)]
    return chunks


def index_signature(chunks):
    """What the FAISS index was built from; a mismatch means: run python src/retrieve.py --build."""
    sig = config.EMBED_MODEL + (" +doc2query" if any(c.get("queries") for c in chunks) else "")
    n_t = sum(1 for c in chunks if c.get("table"))
    return sig + (f" +tables{n_t}" if n_t else "")


def embed_text(chunk):
    """Text used for SEARCHING (BM25, embeddings, reranker). With doc2query the worker-style questions are added.
    The LLM answer only ever sees chunk['text'] (the real manual text)."""
    extra = ("\nWorker questions: " + " ".join(chunk["queries"])) if chunk.get("queries") else ""
    return f"{chunk['doc']}: {chunk['text']}{extra}"




def load_embedder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(config.EMBED_MODEL)


def build_dense_index(chunks, embedder=None):
    import faiss
    embedder = embedder or load_embedder()
    vecs = embedder.encode([embed_text(c) for c in chunks], batch_size=16,
                           normalize_embeddings=True, show_progress_bar=True).astype("float32")
    index = faiss.IndexFlatIP(vecs.shape[1])
    index.add(vecs)
    faiss.write_index(index, str(config.PROCESSED_DIR / "faiss.index"))
    n_q = sum(1 for c in chunks if c.get("queries"))
    n_t = sum(1 for c in chunks if c.get("table"))
    (config.PROCESSED_DIR / "faiss_model.txt").write_text(index_signature(chunks))
    print(f"FAISS index: {index.ntotal} chunks, {vecs.shape[1]} dimensions, model {config.EMBED_MODEL}, "
          f"{n_q} chunks with worker questions, {n_t} table chunks")


class Retriever:
    def __init__(self, dense=True, embedder=None):
        self.chunks = load_chunks()
        self.bm25 = BM25Okapi([tokenize(embed_text(c)) for c in self.chunks])
        self.index = self.embedder = self.reranker = None
        self.last_rewrite = ""
        self._llm_cache = {}     # (kind, question) -> LLM text, so the same question is not sent twice
        if dense:
            import faiss
            built_with = config.PROCESSED_DIR / "faiss_model.txt"
            expected = index_signature(self.chunks)
            if built_with.exists() and built_with.read_text().strip() != expected:
                raise SystemExit(f"The FAISS index was built for '{built_with.read_text().strip()}', but now it should be "
                                 f"'{expected}'. Run: python src/retrieve.py --build")
            self.index = faiss.read_index(str(config.PROCESSED_DIR / "faiss.index"))
            self.embedder = embedder or load_embedder()

    # each method returns a list of (chunk_index, score), best first
    def search_bm25(self, query, n=config.CANDIDATES):
        scores = self.bm25.get_scores(tokenize(query))
        top = np.argsort(-scores)[:n]
        return [(int(i), float(scores[i])) for i in top if scores[i] > 0]

    def search_dense(self, query, n=config.CANDIDATES):
        q = self.embedder.encode([config.EMBED_QUERY_PREFIX + query],
                                 normalize_embeddings=True).astype("float32")
        scores, ids = self.index.search(q, n)
        return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0]

    def _rrf(self, query, w_bm25, w_dense, n):
        fused = {}
        for w, ranking in ((w_bm25, self.search_bm25(query, n)), (w_dense, self.search_dense(query, n))):
            for rank, (i, _) in enumerate(ranking, start=1):
                fused[i] = fused.get(i, 0.0) + w / (config.RRF_K + rank)
        return sorted(fused.items(), key=lambda x: -x[1])[:n]

    def search_hybrid(self, query, n=config.CANDIDATES):
        return self._rrf(query, 1.0, 1.0, n)

    def search_routed(self, query, n=config.CANDIDATES):
        """Decision rule: an error code in the question means exact matching matters most."""
        if HAS_CODE.search(query):
            return self._rrf(query, 1.0, config.ROUTE_LOW_WEIGHT, n)
        return self._rrf(query, config.ROUTE_LOW_WEIGHT, 1.0, n)

    def search_rerank(self, query, n=config.CANDIDATES):
        if self.reranker is None:
            from sentence_transformers import CrossEncoder
            self.reranker = CrossEncoder(config.RERANK_MODEL)
        cands = self.search_routed(query, config.RERANK_CANDIDATES)
        scores = self.reranker.predict([(query, embed_text(self.chunks[i])) for i, _ in cands])
        return sorted(((i, float(s)) for (i, _), s in zip(cands, scores)), key=lambda x: -x[1])[:n]

    def search_multi(self, query, n=config.CANDIDATES):
        """Query decomposition: split a question with several parts at 'and' / ';', search every part
        with rerank, and take turns picking the best chunk of each part, so every part is covered."""
        parts = split_question(query)
        if len(parts) < 2:
            return self.search_rerank(query, n)
        rankings = [self.search_rerank(p, n) for p in parts]
        merged, seen = [], set()
        for rank in range(n):
            for ranking in rankings:
                if rank < len(ranking) and ranking[rank][0] not in seen:
                    seen.add(ranking[rank][0])
                    merged.append((ranking[rank][0], ranking[rank][1]))
        return merged[:n]

    def search_rewrite(self, query, n=config.CANDIDATES):
        """Query rewriting: for a question without an error code, the LLM first translates the worker's
        words into manual words ('too hot' -> 'maximum operating temperature exceeded'). Both versions
        are searched (with multi) and take turns, so the original wording is never lost."""
        if HAS_CODE.search(query):
            return self.search_multi(query, n)
        from generate import rewrite_query
        rewritten = self._llm("rewrite", query, rewrite_query)
        self.last_rewrite = rewritten
        rankings = [self.search_multi(query, n)] + ([self.search_rerank(rewritten, n)] if rewritten else [])
        return self._interleave(rankings, n)

    def _llm(self, kind, query, fn):
        if (kind, query) not in self._llm_cache:
            self._llm_cache[(kind, query)] = fn(query)
        return self._llm_cache[(kind, query)]

    @staticmethod
    def _interleave(rankings, n):
        """Take turns: best of ranking 1, best of ranking 2, second of ranking 1, ... (no duplicates)."""
        merged, seen = [], set()
        for rank in range(n):
            for ranking in rankings:
                if rank < len(ranking) and ranking[rank][0] not in seen:
                    seen.add(ranking[rank][0])
                    merged.append(ranking[rank])
        return merged[:n]

    def search_rewrite_only(self, query, n=config.CANDIDATES):
        """Experiment: multi + query rewriting, WITHOUT the error-code limit."""
        return self.search_rewrite(query, n)

    def search_limit_only(self, query, n=config.CANDIDATES):
        """Experiment: multi + error-code limit, WITHOUT query rewriting (no extra LLM call)."""
        return self.search_multi(query, n)

    def search_smart(self, query, n=config.CANDIDATES):
        """Decision rule: rewrite only PROBLEM DESCRIPTIONS ("The gripper got too hot"), because there the
        worker's words differ most from the manual. Error codes, how-to and factual questions (start with
        How/What/... or end with '?') are already worded well and go to multi unchanged (no extra LLM call)."""
        if is_problem_description(query):
            return self.search_rewrite(query, n)
        return self.search_multi(query, n)

    def search_hyde(self, query, n=config.CANDIDATES):
        """HyDE only for PROBLEM DESCRIPTIONS: the LLM writes a fake manual passage ('release the joint brakes
        and push the arm by hand (backdrive) ...'). A fake manual passage looks more like the real manual page
        than the worker's sentence does, so it is easier to find. The original question is searched too and
        both take turns, so the worker's own words are never lost. Everything else = multi (no LLM call)."""
        if not is_problem_description(query):
            return self.search_multi(query, n)
        from generate import hyde_passage
        passage = self._llm("hyde", query, hyde_passage)
        self.last_rewrite = passage
        rankings = [self.search_multi(query, n)] + ([self.search_rerank(passage, n)] if passage else [])
        return self._interleave(rankings, n)

    def search_combo(self, query, n=config.CANDIDATES):
        """Decision rule: a PROBLEM DESCRIPTION goes to plain hybrid search (the cross-encoder reranker was trained
        on web questions and pushes the right manual page out for worker sentences). Error codes, how-to and
        multi-part questions go to smart, where code-first, splitting and the reranker help."""
        if is_problem_description(query):
            return self.search_hybrid(query, n)
        return self.search_smart(query, n)

    def limit_error_codes(self, query, ranking, k):
        """Decision rule: a question WITHOUT an error code may use at most MAX_EC_NO_CODE error-code chunks
        in its top k, so troubleshooting pages from the other manuals are not crowded out."""
        if HAS_CODE.search(query):
            return ranking
        keep, later, ec = [], [], 0
        for i, s in ranking:
            if self.chunks[i]["doc"] == config.EC_NAME:
                if ec >= config.MAX_EC_NO_CODE:
                    later.append((i, s))
                    continue
                ec += 1
            keep.append((i, s))
        return keep + later

    def code_first(self, query, ranking):
        """Decision rule: if the question names an error code, chunks with exactly that code go first.
        'C162' matches chunk codes C162 and C162A..; 'C157A2' matches only C157A2."""
        codes = {m.group(0).upper() for m in HAS_CODE.finditer(query)}
        if not codes:
            return ranking

        def matches(i):
            code = (self.chunks[i].get("code") or "").upper()
            return any(code == c or (("A" not in c[1:]) and code.startswith(c + "A")) for c in codes)

        exact = [i for i, c in enumerate(self.chunks) if matches(i)]
        seen = set(exact)
        return [(i, 999.0) for i in exact] + [(i, s) for i, s in ranking if i not in seen]

    def search(self, query, method="hybrid", k=config.TOP_K):
        fn = getattr(self, "search_" + method)
        ranking = fn(query)
        if method in ("routed", "rerank", "multi", "rewrite", "rewrite_only", "limit_only", "smart", "hyde", "combo"):
            ranking = self.code_first(query, ranking)
        if method in ("rewrite", "limit_only"):
            ranking = self.limit_error_codes(query, ranking, k)
        return [dict(self.chunks[i], score=round(s, 4)) for i, s in ranking[:k]]


if __name__ == "__main__":
    if "--build" in sys.argv:
        build_dense_index(load_chunks())
    else:
        query = " ".join(a for a in sys.argv[1:] if not a.startswith("--")) or "C157A2"
        r = Retriever()
        for method in METHODS:
            print(f"\n[{method}] {query}")
            for c in r.search(query, method):
                print(f"  {c['doc']}, p. {c['page']}  ({c['score']})  {c['text'][:90]}...")
