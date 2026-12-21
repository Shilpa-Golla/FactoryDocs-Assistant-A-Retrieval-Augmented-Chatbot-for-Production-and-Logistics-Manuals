"""Shared settings for FactoryDocs Assistant. Change values here, not in the other files."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"              # put the 4 PDFs here
PROCESSED_DIR_ALL = ROOT / "data" / "processed"  # chunks + indexes for all 4 manuals
RESULTS_DIR = ROOT / "results"
TEST_SET = ROOT / "data" / "test_set.csv"

# file name -> short manual name shown in citations
ALL_DOCS = {
    "ErrorCodes.pdf": "UR Error Codes Directory",
    "710-965-00_UR5e_User_Manual_en_Global.pdf": "UR5e User Manual",
    "2F-85_2F-140_UR_PDF_20200211.pdf": "Robotiq 2F-85/2F-140 Manual",
    "e-Series_Service_Manual_en.pdf": "UR e-Series Service Handbook",
}
ERROR_CODE_FILE = "ErrorCodes.pdf"  # chunked by error code instead of fixed size
EC_NAME = ALL_DOCS[ERROR_CODE_FILE]

# Which manuals the chatbot uses. Start small, scale later:
#   ["710-965-00_UR5e_User_Manual_en_Global.pdf"]  -> UR5e User Manual only
#   None                                            -> all 4 manuals
ACTIVE_DOCS = None
DOCS = {f: n for f, n in ALL_DOCS.items() if ACTIVE_DOCS is None or f in ACTIVE_DOCS}
# every scope gets its own folder, so the 4-manual index is never overwritten
PROCESSED_DIR = PROCESSED_DIR_ALL if ACTIVE_DOCS is None else ROOT / "data" / "processed_ur5e"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

# chunking (fixed-size chunks for the 3 normal manuals)
CHUNK_MODE = "fixed"    # "section": one chunk per manual section, split into pieces of at most SECTION_MAX; "fixed": 800-char pieces per page
SECTION_MAX = 500       # section mode: max characters per piece (tested: no gain over fixed, see LABEL_FIXES/report)
SECTION_MIN = 150       # section mode: shorter sections (e.g. a bare heading) are merged into the next one
SECTION_OVERLAP = 100   # section mode: characters repeated when a long section is split
CHUNK_SIZE = 800      # characters per chunk
CHUNK_OVERLAP = 100   # characters repeated from the previous chunk
SECTION_TITLES = False # put the section title in front of every chunk (re-run extract.py + retrieve.py --build)

# doc2query (document expansion): the LLM writes worker-style questions for every manual chunk once
# (python src/expand.py), they are added to the chunk for searching only (python src/retrieve.py --build)
DOC2QUERY = True
DOC2QUERY_N = 3       # questions per chunk

# tables: every table in the 3 manuals is read with PyMuPDF (page.find_tables) and stored as extra chunks,
# one line per row with the column names ("Parameter: Supply current | Max: 2000 | Unit: mA")
TABLES = False

# retrieval
EMBED_MODEL = "sentence-transformers/all-mpnet-base-v2"   # best with rerank; small: all-MiniLM-L6-v2
EMBED_QUERY_PREFIX = ""   # bge models want: "Represent this sentence for searching relevant passages: "
# other embedding models to compare (after changing, run: python src/retrieve.py --build)
#   "BAAI/bge-small-en-v1.5"                    (384 dims, same speed, set EMBED_QUERY_PREFIX as above)
#   "sentence-transformers/all-mpnet-base-v2"   (768 dims, slower)
TOP_K = 5             # chunks given to the LLM
RRF_K = 60            # constant from Cormack et al. 2009
CANDIDATES = 50       # how many results each retriever passes to the fusion step
ROUTE_LOW_WEIGHT = 0.3     # routed search: weight of the less trusted retriever
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RERANK_CANDIDATES = 30     # how many routed results the cross-encoder re-sorts
MAX_EC_NO_CODE = 2         # "rewrite": max error-code chunks in the top k when the question has no code

# generation (Ollama must be running: `ollama serve`)
OLLAMA_URL = "http://localhost:11434/api/chat"
LLM_MODEL = "llama3.2:3b"   # 8 GB Mac; with 16 GB+ RAM: "llama3.1:8b"
TEMPERATURE = 0
REFUSAL = "I don't know"
