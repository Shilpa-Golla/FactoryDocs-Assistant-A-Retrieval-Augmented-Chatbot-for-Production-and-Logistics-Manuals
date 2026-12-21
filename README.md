# FactoryDocs Assistant

**A Retrieval-Augmented Chatbot for Robot Error Diagnosis in Production**

> Case Study: Intelligent Systems in Production (MDM-2) · Deggendorf Institute of Technology (THD)
> Track: Software & Simulation · Lecturer: Hamidreza Heidari, PhD

![Status](https://img.shields.io/badge/status-results%20%26%20evaluation%20(P5)-green)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

**Demo video:** [Watch the FactoryDocs Assistant demo](https://drive.google.com/file/d/1p5im-Q3x6n9nsiKPxZeE8YMuqMirzfTq/view?usp=sharing)

---

## About the project

Collaborative robots like the Universal Robots UR5e are widely used in production, for example to load CNC machines or pick and place parts. In real operation, the robot often stops itself for safety (a protective stop) and shows an error code, such as C153 (position deviates from path) or C157 (collision detected by joint). When the robot stops, the connected machine and material flow stop too.

The cause and the fix are spread across several long manuals: the error code directory, the robot user manual, the gripper manual and the service handbook. Workers often describe the problem in their own words, which simple keyword search (Ctrl+F) cannot handle. General AI chatbots can give confident but wrong answers, which can damage machines or hurt people.

**FactoryDocs Assistant** lets the worker type the error code or the problem and answers **only** from these manuals, using Retrieval-Augmented Generation (RAG):

- Finds the relevant part of the manual
- A local language model writes a short answer
- **Every answer shows the source pages**
- If the answer is not in the manuals, it says **"I don't know"** instead of guessing
- Runs **locally** with Ollama, so documents never leave the computer

## Input and output

**Input:** an error code (e.g., "C157A2") or a problem in the worker's own words (e.g., "The robot keeps dropping parts")

**Output:** meaning of the error, likely cause, fix steps, and source pages from the manuals, or "I don't know" if the answer is not in the manuals

## Real-world problem

- Protective stops are commonly caused by a wrong payload setting, collisions, dragging cables or high acceleration [8].
- Universal Robots requires that every protective stop is investigated before restarting: "Protective Stop warning message SHALL NOT be reset without a review to determine the fault's root cause" [8].
- Unplanned downtime costs the world's 500 largest companies about $1.4 trillion per year [7].

## How it works

```mermaid
flowchart LR
    A[4 PDF manuals] --> B[Extract text, page kept]
    B --> C[Chunks: 1 per error code + 800-character text chunks]
    C --> D[doc2query: 3 worker-style questions per chunk]
    D --> E[Index: BM25 keywords + FAISS embeddings]
    Q[Worker question] --> F[Combo retriever: top 5 chunks]
    E --> F
    F --> G[Llama 3.2 3B via Ollama]
    G --> H{Answer in chunks?}
    H -- Yes --> I[Answer + source pages + number check]
    H -- No --> J["I don't know"]
```

**Combo retriever (final method):** BM25 and dense search are merged with Reciprocal Rank Fusion (RRF, k = 60).
Problem descriptions use this hybrid search directly; error codes, procedures and multi-part questions also go through a cross-encoder reranker, an error-code-first rule and question splitting.

## What we compared

All methods were tested on the same questions:

| Approach | Result (hit rate@5, final test set) |
|----------|------------------|
| Plain LLM (no manuals) | answer accuracy 2% (baseline) |
| BM25 only | 86% (baseline) |
| Dense only (mpnet + FAISS) | 65% (baseline) |
| Hybrid (BM25 + dense, RRF) | 85% |
| Hybrid + reranker | 91% |
| Query rewriting, HyDE | 90–91%, no gain over combo → dropped |
| **Combo (final)** | **91%, best ranking (MRR 0.81)** |

Also tested and dropped: section-based chunking (500 / 1,000 characters), images and diagrams (vision model), larger LLMs (out of memory on 8 GB).

## Results (P5, 22 Dec 2026)

**Test set:** 100 questions (25 each: error code, problem description, procedure, multi-part) + 21 unanswerable questions.
Search is scored automatically; answers were graded by hand (1 = correct, 0.5 = partly correct, 0 = wrong).

| KPI | Target | Result |
|-----|--------|--------|
| Retrieval hit rate@5 | ≥ 80% | **91%** ✅ |
| Answer accuracy | ≥ 75%, beats baselines | **76%** (plain LLM: 2%) ✅ |
| Refusal rate on unanswerable questions | ≥ 80% | **86%** (18 / 21), 0 false refusals ✅ |
| Median response time (MacBook Air M2, 8 GB) | ≤ 10 s | **4.8 s** ✅ |

**Per question type:**

| Type | Search hit@5 | Answer accuracy |
|------|-------------|-----------------|
| Error code | 100% | 96% |
| Problem description | 64% | 52% |
| Procedure | 100% | 80% |
| Multi-part | 100% | 76% |

**Main finding:** when the right page is retrieved, 82% of answers are correct; when it is missed, only 11%. All search misses are problem descriptions, so finding the right page for worker language is the main remaining challenge.

Full results: `code/results/`.

## Data

We use four public manuals for the UR5e robot and its gripper. **The PDFs are not stored in this repository** (copyright); download them from the original sources and place them in `code/data/raw/`.

| Document | What it gives | Source |
|---|---|---|
| UR Error Codes Directory | Meaning and suggested fix for robot error codes | [Universal Robots](https://www.universal-robots.com/manuals/EN/PDF/Shared/ErrorCodes/ErrorCodes.pdf) |
| UR5e User Manual | Robot settings, e.g., payload and safety | [Universal Robots](https://s3-eu-west-1.amazonaws.com/ur-support-site/262292/710-965-00_UR5e_User_Manual_en_Global.pdf) |
| Robotiq 2F-85 / 2F-140 Manual (for UR) | Gripper problems, e.g., dropped parts | [Robotiq](https://assets.robotiq.com/website-assets/support_documents/document/2F-85_2F-140_UR_PDF_20200211.pdf) |
| UR e-Series Service Handbook | Repair and troubleshooting steps | [Universal Robots](https://www.universal-robots.com/download/manuals-e-seriesur-series/service/service-manual-e-series-english/) |

## Tech stack

| Purpose | Tool |
|---------|------|
| PDF extraction | PyMuPDF (compared with pdfplumber) |
| Keyword search | rank-bm25 |
| Embeddings | sentence-transformers (all-mpnet-base-v2) |
| Vector search | FAISS |
| Fusion | Reciprocal Rank Fusion (k = 60) |
| Reranker | cross-encoder ms-marco-MiniLM-L-6-v2 |
| Language model | Ollama with Llama 3.2 3B, runs locally |
| Evaluation | own script (hit rate@5, MRR, refusals, time) + manual grading |
| Demo app | Streamlit |

## Repository structure

```
├── code/
│   ├── src/          # extract.py, retrieve.py, generate.py, evaluate.py, expand.py, config.py
│   ├── app/          # app.py (Streamlit chat demo)
│   ├── data/         # test sets (CSV), LABEL_FIXES.md; manuals go in data/raw/ (not committed)
│   ├── results/      # final evaluation results (22 Dec 2026)
│   ├── requirements.txt
│   └── README.md     # how to run the code
├── docs/                  # milestone presentations and reports (01_Oct20 … 05_Dec22)
├── Input Documents/
├── References_Documents/
└── README.md
```

## Getting started

```bash
git clone https://github.com/Shilpa-Golla/FactoryDocs-Assistant-A-Retrieval-Augmented-Chatbot-for-Production-and-Logistics-Manuals.git
cd FactoryDocs-Assistant-A-Retrieval-Augmented-Chatbot-for-Production-and-Logistics-Manuals/code

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Install Ollama (https://ollama.com) and download the model
ollama pull llama3.2:3b

# Put the 4 manuals into data/raw/, then:
python src/extract.py              # read the PDFs and build the chunks
python src/retrieve.py --build     # build the search index
streamlit run app/app.py           # start the chat app
```

Run the evaluation:

```bash
python src/evaluate.py --test data/test_set_dec22.csv --method combo --llm
```

## Milestones

| Phase | Date | Deliverable | Status |
|-------|------|-------------|--------|
| P1 | 20 Oct 2026 | Proposal, tech stack, MVP definition | ✅ |
| P2 | 03 Nov 2026 | Bibliography report, input documents selected, test plan | ✅ |
| P3 | 24 Nov 2026 | Theoretical framework, methodology, system design; BM25 feasibility check | ✅ |
| P4 | 08 Dec 2026 | Detailed modelling, algorithms, implementation, experimental design | ✅ |
| P5 | 22 Dec 2026 | Results, evaluation & discussion, live demo | ✅ |
| Final | 12 Jan 2027 | IEEE report and final presentation | ⏳ |

## Team

| Name | Role |
|------|------|
| Divi Teja Dimmiti | Team Lead · system design, search methods, LLM & evaluation |
| Shilpa Golla | PDF extraction, chunking & literature review |
| Vijay Boyapati | Test sets, evaluation runs & Streamlit demo |

## Safety notice

FactoryDocs Assistant is a **decision aid** for a university project. It is not a replacement for official manuals or safety procedures. Always check the cited page and follow your company's safety rules.

## References

1. P. Lewis et al., "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks," *NeurIPS*, 2020.
2. Y. Gao et al., "Retrieval-Augmented Generation for Large Language Models: A Survey," arXiv:2312.10997, 2023.
3. G. V. Cormack, C. L. A. Clarke and S. Buettcher, "Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods," *ACM SIGIR*, 2009.
4. N. Reimers and I. Gurevych, "Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks," *EMNLP*, 2019.
5. J. Johnson, M. Douze and H. Jégou, "Billion-scale similarity search with GPUs," *IEEE Trans. Big Data*, vol. 7, no. 3, pp. 535–547, 2021.
6. S. Robertson and H. Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond," *Found. Trends Inf. Retr.*, 2009.
7. Siemens AG, "The True Cost of Downtime 2024," Siemens Digital Industries, 2024. [Online]. Available: https://assets.new.siemens.com/siemens/assets/api/uuid:1b43afb5-2d07-47f7-9eb7-893fe7d0bc59/TCOD-2024_original.pdf
8. Universal Robots, "Understanding Protective Stops," support article, 2026. [Online]. Available: https://www.universal-robots.com/articles/ur/robot-care-maintenance/understanding-protective-stops/
9. R. Nogueira, W. Yang, J. Lin and K. Cho, "Document Expansion by Query Prediction," arXiv:1904.08375, 2019.
10. N. Thakur et al., "BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models," *NeurIPS Datasets and Benchmarks*, 2021.
