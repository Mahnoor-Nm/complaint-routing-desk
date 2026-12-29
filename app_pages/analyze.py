import streamlit as st

import ui_design as ui
from cases import ticket_code
from database import save_complaint
from duplicates import similar_pairs
from privacy import mask
from session import current_user
from tickets import submit
from ui_shared import complaint_ticket, explain, get_ml, get_router, history, saved_slip, short, slip_status
from urgency import detect_urgency


MIN_WORDS = 3
MAX_CHARS = 10000

EXAMPLES = {
    "Stolen card": "My debit card was stolen yesterday and someone made unauthorized "
                   "transactions at three stores. The bank says it can take weeks to refund me.",
    "Debt collector": "A debt collector keeps calling me at work about a medical bill I "
                      "already paid. I sent a validation letter but they never responded.",
    "Mortgage": "My mortgage servicer misapplied my escrow payment and now says I am "
                "behind. I am worried about foreclosure.",
    "Card NOT stolen": "My card was not stolen, I just want to know why my credit limit "
                       "was lowered without notice.",
    "Unclear": "I am very unhappy with the service I received and nobody helps me.",
}

def load_example():
    choice = st.session_state.get("example")
    if choice:
        st.session_state["complaint_text"] = EXAMPLES[choice]


ui.title("Where should this complaint go?",
         "Paste a complaint. The keyword router picks a category and shows the words that decided it.")

desk, result_side = st.columns([5, 6], gap="large")

with desk:
    st.pills("Try an example", list(EXAMPLES), key="example", on_change=load_example)
    with st.form("complaint_form", border=False):
        text = st.text_area(
            "Complaint text",
            key="complaint_text",
            height=230,
            max_chars=MAX_CHARS,
            placeholder="Example: My student loan servicer has not applied my last two payments...",
        )
        submitted = st.form_submit_button("Analyze complaint", type="primary", width="stretch")

    if submitted:
        words = text.split()
        if len(words) < MIN_WORDS:
            st.session_state.pop("latest", None)   # don't show an old result under a warning
        if not text.strip():
            st.warning("Please enter a complaint before analyzing.", icon=":material/edit_note:")
        elif len(words) < MIN_WORDS:
            st.warning(
                f"Please write at least {MIN_WORDS} words so the router has something to work with.",
                icon=":material/edit_note:",
            )
        else:
            typed, text = text, mask(text)   # card numbers and similar are never saved
            try:
                result = get_router().route(text)
                urgency, urgency_matches = detect_urgency(text)
                ml = get_ml()
                ml_result = ml.predict(text) if ml else None
                row_id = save_complaint(text, result, urgency, urgency_matches, ml_result=ml_result,
                                        created_by=current_user()["username"])
            except Exception as error:  # show a clear message instead of a crash
                st.error(f"The complaint could not be analyzed: {error}", icon=":material/error:")
            else:
                st.session_state["latest"] = {
                    "id": row_id, "result": result, "urgency": urgency,
                    "urgency_matches": urgency_matches, "ml": ml_result, "masked": text != typed,
                }
                st.toast(f"{ticket_code(row_id)} analyzed and saved.", icon=":material/check:")
                with st.spinner("Saving the result..."):
                    submit(row_id)   # creates the Zendesk ticket, if connected

latest = st.session_state.get("latest")
if latest:
    everything = history()
    saved = everything[everything["id"] == latest["id"]]
with result_side:
    if not latest:
        ui.draw('<div class="slip"><div class="to">Routing slip</div><h2>Waiting for a complaint</h2>'
                '<p class="mute">The category, confidence, deciding words and urgency will appear here.</p></div>')
    elif len(saved) and slip_status(saved.iloc[0]) in ("decided", "duplicate"):
        saved_slip(saved.iloc[0])   # a person has dealt with it since
    else:
        result, ml_result = latest["result"], latest["ml"]
        status, best = result["status"], result["best_guess"]
        if status == "tie":
            heading = " / ".join(short(c) for c in result["category"])
        elif status == "unassigned":
            heading = "Unassigned"
        else:
            heading = short(best)

        if ml_result is None:
            opinion = "Not available. Run python build_ml.py to create it."
        else:
            verdict = "Agrees with the router" if ml_result["category"] == best else "Disagrees with the router"
            opinion = f"{verdict}: {short(ml_result['category'])}, {ml_result['confidence']:.0%} confident."

        ui.slip(
            latest["id"], heading, status, result["confidence"], get_router().review_threshold,
            result["complaint"], result["matched_terms"].get(best, [])[:8], latest["urgency_matches"],
            alternatives=[(short(c), share) for c, share in result["top_alternatives"]],
            second_opinion=opinion, note=explain(status, result["confidence"], short(result["top_alternatives"][1][0])),
            code=ticket_code(latest["id"]), ticket=complaint_ticket(latest["id"], needs_review=status != "assigned"),
        )

if latest:
    if latest["masked"]:
        st.info("Sensitive details in the text were hidden before saving.", icon=":material/visibility_off:")
    texts = {row["id"]: row["complaint"] for row in everything.to_dict("records")}
    alike = similar_pairs(texts, only=latest["id"])[:3]
    if alike:
        st.warning(
            "It may be a duplicate of " + ", ".join(f"{ticket_code(other)} ({score:.0%} alike)" for _, other, score in alike)
            + ". Open it in the inbox to compare them and mark it as a duplicate.", icon=":material/content_copy:")
    if st.button("Open in the inbox", icon=":material/inbox:", key="open_latest"):
        st.switch_page("app_pages/inbox.py", query_params={"case": latest["id"]})
    with st.expander("Scores behind the confidence"):
        st.dataframe(
            [{"Category": short(c), "Score": score, "Confidence": latest["result"]["confidences"][c]}
             for c, score in sorted(latest["result"]["scores"].items(), key=lambda item: -item[1])],
            hide_index=True,
            column_config={"Confidence": st.column_config.ProgressColumn(
                format="percent", min_value=0, max_value=1)},
            alt="Score and confidence of every category",
        )
        st.caption("Score = sum of matched keyword weights. Confidence turns the scores "
                   "into shares that add up to 100%.")
