import streamlit as st

import ui_design as ui
from database import save_complaint
from tickets import submit
from ui_shared import complaint_ticket, get_ml, get_router, short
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

NEXT_STEP = {
    "assigned": "Routed automatically.",
    "review": "The router is not confident enough. This complaint is in the review queue for a person to confirm.",
    "tie": "Two categories have the same score. This complaint is in the review queue for a person to decide.",
    "unassigned": "No category had enough evidence. This complaint is in the review queue as unassigned.",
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
            try:
                result = get_router().route(text)
                urgency, urgency_matches = detect_urgency(text)
                ml = get_ml()
                ml_result = ml.predict(text) if ml else None
                row_id = save_complaint(text, result, urgency, urgency_matches, ml_result=ml_result)
            except Exception as error:  # show a clear message instead of a crash
                st.error(f"The complaint could not be analyzed: {error}", icon=":material/error:")
            else:
                st.session_state["latest"] = {
                    "id": row_id, "result": result, "urgency": urgency,
                    "urgency_matches": urgency_matches, "ml": ml_result,
                }
                st.toast(f"Complaint #{row_id} analyzed and saved.", icon=":material/check:")
                with st.spinner("Saving the result..."):
                    submit(row_id)   # creates the Zendesk ticket, if connected

latest = st.session_state.get("latest")
with result_side:
    if not latest:
        ui.draw('<div class="slip"><div class="to">Routing slip</div><h2>Waiting for a complaint</h2>'
                '<p class="mute">The category, confidence, deciding words and urgency will appear here.</p></div>')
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
            second_opinion=opinion, note=NEXT_STEP.get(status, ""),
            ticket=complaint_ticket(latest["id"], needs_review=status != "assigned"),
        )

if latest:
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
