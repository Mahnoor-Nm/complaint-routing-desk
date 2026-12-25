import os

import pandas as pd
import streamlit as st

import ui_design as ui
from ui_shared import get_ml, get_router, short


router = get_router()
ml = get_ml()
info = router.info

ui.title("Every decision can be traced to a word",
         "The keyword router decides, on this computer, with no outside AI service. "
         "If Zendesk is connected, it only receives the finished result.")

steps = [
    ("Clean the text", "Lower-case it, remove masked details (XXXX, numbers) and stopwords, then collect "
                       "every word and two-word phrase."),
    ("Add up the weights", f"Each of the {len(router.categories)} categories has its own keyword dictionary. "
                           "A category's score is the sum of its keywords found, each counted once."),
    ("Check confidence", f"Scores become a confidence (softmax, temperature {router.temperature}). "
                         f"{router.review_threshold:.0%} or more is routed. Below that, or on a tie, a person decides."),
    ("Check urgency", "A separate phrase and pattern matcher flags urgent situations and understands negation: "
                      "“card stolen” is urgent, “card not stolen” is not."),
]
ui.draw('<div class="steps">' + "".join(f"<div><h3>{h}</h3><p>{p}</p></div>" for h, p in steps) + "</div>")
st.caption(f"Unassigned: top score below {router.min_score} or confidence below {router.min_confidence:.0%}.")

summary_path = "results/final_evaluation_summary.csv"
if os.path.exists(summary_path):
    summary = pd.read_csv(summary_path)
    best = summary[(summary["Labels"] == 9) & ~summary["Method"].str.contains("automatic only")]
    names = best["Method"].str.replace(" - best guess", "", regex=False)
    ui.draw(
        '<h2>Tested on 519 complaints it had never seen</h2><p class="mute">Macro F1 across the 9 categories, '
        'counting every best guess. These complaints were never used for training or tuning.</p><div class="dark">'
        + ui.bars(zip(names, best["Macro F1"]), 100, "{:.1f}%", highlight="Keyword router v2") + "</div>"
    )
    with st.expander("All results, for 9 and 18 categories"):
        summary["Labels"] = summary["Labels"].map({9: "9 normalized", 18: "18 original"})
        summary = summary.sort_values("Labels", key=lambda s: s.str.startswith("18"), kind="stable")
        st.dataframe(summary, hide_index=True, alt="Final evaluation summary")
        st.caption("Full reports: `results/final_evaluation_output.txt`.")
else:
    st.caption("Run `python evaluate_final.py` to produce the results.")

left, right = st.columns(2, gap="large")
with left:
    ui.draw('<h2>Keyword router</h2><p class="mute">The main engine</p>')
    st.markdown(
        f"- Keywords per category: {info.get('dictionary_size', '—')}\n"
        f"- Trained on: {info.get('trained_on', '—')}\n"
        f"- Weights: smoothed log-odds from our own counting code, no ML library\n"
        f"- Built: {info.get('built', '—')}"
    )
with right:
    ui.draw('<h2>ML second opinion</h2><p class="mute">Experimental, never the decision maker</p>')
    if ml is None:
        st.caption("Not available. Run `python build_ml.py`.")
    else:
        st.markdown(
            f"- Model: TF-IDF + {ml.info.get('config', '—')}\n"
            f"- Trained on: {ml.info.get('trained_on', '—')}\n"
            f"- Confidence threshold: {ml.threshold:.0%}"
        )

with st.expander("Category list and mapping from the original 18 labels"):
    mapping = pd.read_csv("category_mapping.csv")
    mapping["Normalized product"] = mapping["Normalized product"].map(short)
    st.dataframe(mapping, hide_index=True, alt="Original to normalized category mapping")
