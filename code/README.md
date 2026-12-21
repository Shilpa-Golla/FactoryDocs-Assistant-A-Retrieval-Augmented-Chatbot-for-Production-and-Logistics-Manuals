# FactoryDocs Assistant – Code

A local RAG (retrieval-augmented generation) chatbot that answers questions about four robot manuals:
UR5e User Manual, UR Error Codes Directory, UR e-Series Service Handbook and Robotiq 2F-85/2F-140 Manual.
Everything runs offline on one laptop (tested on a MacBook Air M2, 8 GB).

## Final system

| Part | Choice |
|---|---|
| Extraction | PyMuPDF, page numbers kept, contents pages removed |
| Chunks | 1 chunk per error code + 800-character text chunks (100 overlap): 2,225 chunks |
| doc2query | 3 worker-style questions per text chunk, used for search only |
| Search | combo: BM25 + mpnet vectors (FAISS) merged with RRF; problem descriptions → hybrid, everything else → reranker + error-code rules |
| Answer | Llama 3.2 3B in Ollama, temperature 0, grounded prompt, format by question type, number check |
| App | Streamlit |

## Results (final test set, 100 questions + 21 unanswerable)

| KPI | Result |
|---|---|
| Retrieval hit rate@5 | 91% |
| Answer accuracy (graded 1 / 0.5 / 0) | 76% |
| Correct refusals on unanswerable questions | 86% (18 / 21), 0 false refusals |
| Median response time | 4.8 s |

## Folder structure

```
src/       extract.py, retrieve.py, generate.py, evaluate.py, expand.py, config.py
app/       app.py (Streamlit chat)
data/      test sets (CSV) and LABEL_FIXES.md; put the 4 manual PDFs in data/raw/
results/   result files of the final evaluation (22 Dec 2026)
```

The manual PDFs are not included (copyright). Download them from Universal Robots and Robotiq and place them in `data/raw/`.

## How to run

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull llama3.2:3b

python src/extract.py                 # read the PDFs and build the chunks
python src/retrieve.py --build        # build the search index
streamlit run app/app.py              # start the chat app
```

Evaluation:

```
python src/evaluate.py --test data/test_set_dec22.csv --method combo --llm
```
