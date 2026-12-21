"""Simple Streamlit chat demo.  Run:  streamlit run app/app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import streamlit as st  # noqa: E402

import config  # noqa: E402
from generate import answer_rag  # noqa: E402
from retrieve import Retriever  # noqa: E402

st.set_page_config(page_title="FactoryDocs Assistant", page_icon="🤖")
st.title("FactoryDocs Assistant")
st.caption(f"Answers only from: {', '.join(config.DOCS.values())} - with source pages. Decision aid only: "
           "always check the cited page and follow your safety rules.")


@st.cache_resource
def get_retriever():
    return Retriever()


method = st.sidebar.selectbox("Retrieval", ["combo", "smart", "hyde", "rerank", "hybrid", "bm25", "dense"])
k = st.sidebar.slider("Top-k chunks", 1, 10, config.TOP_K)

if "history" not in st.session_state:
    st.session_state.history = []
for role, text in st.session_state.history:
    st.chat_message(role).markdown(text)

question = st.chat_input("Describe the problem or ask how to do something")
if question:
    st.chat_message("user").markdown(question)
    with st.spinner("Searching the manuals..."):
        chunks = get_retriever().search(question, method, k)
        res = answer_rag(question, chunks)
    reply = res["answer"]
    if res.get("unsupported_numbers"):
        reply += ("\n\n⚠️ **Check:** the number(s) " + ", ".join(res["unsupported_numbers"]) +
                  " do not appear in the retrieved manual text. Check the cited page before using them.")
    reply += "\n\n**Retrieved:** " + " · ".join(res["sources"]) + f"\n\n_{res['seconds']} s_"
    st.chat_message("assistant").markdown(reply)
    with st.expander("Show retrieved text"):
        for c in chunks:
            st.markdown(f"**{c['doc']}, p. {c['page']}**  \n{c['text']}")
    st.session_state.history += [("user", question), ("assistant", reply)]
