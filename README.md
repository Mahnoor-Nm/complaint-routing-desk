# ResolveIQ: Intelligent Complaint Routing Desk

CIC-401 NLP assignment, Group 6, project option 3 ("Complaint routing desk").

A Streamlit app that takes a consumer complaint written in plain English and:

1. **Routes it to a product category** with a **weighted keyword router**. Each
   category has an explicit dictionary of weighted keywords and phrases, and the
   router handles ties, low confidence (a review queue) and an unassigned queue
   (`router.py`).
2. **Flags urgent complaints** with a phrase matcher that understands negation
   (`urgency.py`). For example, "card stolen" is urgent, but "card not stolen" is not.
3. **Shows the evidence**: the decisive keywords and their weights, a confidence
   score, and the top alternative categories.
4. **Lets a person review uncertain complaints.** The review queue can confirm or
   correct the router's suggestion.
5. **Saves everything** in SQLite (`complaints.db`), so results survive a restart.
6. **Works as a small support desk.** Every complaint has a ticket ID, status, priority, agent,
   notes and a response target. There are user accounts, an audit log, reports and backups.
7. **Has a customer chat.** A customer describes a problem without an account. A rule-based assistant asks
   for missing details, and the same router and urgency detector process the complaint.
8. **Can create support tickets in Zendesk** (optional). The finished result is sent through
   Zendesk's REST API, and the ticket ID and delivery status are saved. Zendesk takes no part
   in routing or urgency detection, and the app works fully without it.

An **experimental ML model** (TF-IDF + linear classifier) is shown next to each
result as a clearly labelled *second opinion*. It never makes the routing decision.
The assessed method is the keyword router.

---

## Dataset

- **Source:** "Consumer Complaints Database" by Sebastien Verpile on Kaggle:
  https://www.kaggle.com/datasets/sebastienverpile/consumercomplaintsdata
  (version 1, last updated 27 Jan 2018, license CC0 Public Domain). The original
  data comes from the US Consumer Financial Protection Bureau (CFPB):
  https://catalog.data.gov/dataset/consumer-complaint-database.
  The dataset page notes that "Date received" and "Date sent to company" are
  swapped. We use neither column.
- **Import:** download `Consumer_Complaints.csv` into `dataset/`, then run
  `python clean_dataset.py`.
- **Fields used:** `Complaint ID`, `Product` (the original label), `Sub-product`
  (only used to map labels), and `Consumer complaint narrative` (the text).
- **Cleaning:** 903,983 raw rows produce **195,317 accepted** complaints.
  708,666 were skipped: 704,013 had no narrative, and the rest were empty or exact
  duplicates. IDs and the original text are kept unchanged.

### Category normalization: 18 original labels to 9 current CFPB products

The data contains CFPB's **old** product list (used until 22 April 2017) and its
**new** list (from 24 April 2017). Several pairs are the same product under two
names, for example "Credit card" and "Credit card or prepaid card". Only the
complaint date separates them, so no text-based method can tell them apart.

We therefore add a separate column, `Normalized product`, using CFPB's own
crosswalk: ["Summary of product and sub-product changes", effective 24 April 2017](https://files.consumerfinance.gov/f/documents/201704_cfpb_Summary_of_Product_and_Sub-product_Changes.pdf).

- The original `Product` labels are **never changed**.
- The full mapping is in `category_mapping.py`, and as a table in `category_mapping.csv`.
- Consumer Loan, Other financial service and Prepaid card are split by CFPB's
  `Sub-product` field. That is a label field, not the complaint text.
- **Four rows are our own judgment, not official CFPB mappings:**
  - Legacy "Virtual currency" goes to the money-transfer product, by meaning.
    CFPB names no legacy product for it.
  - "Cashing a check without an account", "Other special purpose card" and
    "Transit card" stay with their parent product. CFPB dropped these
    sub-products without saying where they went.
- These decisions were made from CFPB's document and development-data counts,
  never from the held-out test complaints. The same function maps the training,
  validation and test labels.

All results below are reported for **both** label sets.

## How the keyword router works (version 2)

1. **Preprocessing** (`text_processing.py`, our own code): lower-case the text,
   remove masks (XXXX), numbers and stopwords, then collect words and two-word phrases.
2. **Dictionaries** (`build_router.py`, our own counting code, no ML library):
   for each category, each term gets the weight
   `log( P(term | category) / P(term | other categories) )`, with add-one smoothing.
   The strongest positive terms are kept as that category's explicit dictionary:
   4,000 per category, saved in `models/router_9.json` and `models/router_18.json`.
3. **Scoring:** a category's score is the sum of the weights of its terms found
   in the complaint, each counted once.
4. **Confidence:** a softmax of the scores, with a temperature chosen on
   validation data.
5. **Decision:**
   - *unassigned* if there is almost no evidence (top score < 1, or confidence < 20%)
   - *tie* if two categories share the top score
   - *review* if confidence is below the review threshold (70%, chosen on validation)
   - otherwise *routed automatically*

Version 1, the hand-written keyword lists, is kept in `router_v1.py` and
`category_keywords.py` for comparison.

## Fair evaluation method

- **Held-out test set:** 519 complaints in `dataset/evaluation_30.csv` (30 per
  original category, 9 for Virtual currency). They are removed from all
  development data by Complaint ID, and none of their narratives appear in
  training. They were used **once**, by `evaluate_final.py`, after all models,
  dictionaries, thresholds and mappings were frozen.
- **Development data:** the other 194,798 complaints, split 80/20 into training
  and validation (`dataset/dev_split.csv`). Every choice was made on the
  validation set: dictionary size, minimum count, temperature, review
  threshold, ML configuration and ML threshold. Validation is weighted so each
  original category counts equally, like the test set. The final models were then
  re-fitted on all development data with those settings.
- **Note:** in an earlier round (17 Dec), the v1 router and an earlier ML model
  were each scored once on these 519 complaints. Nothing was tuned on them. The
  v1 keyword lists were hand-tuned on the full dataset before the test set existed.

## Final results (519 held-out complaints, run 18 Dec 2026)

**Best guess** means every complaint counts with the router's top category.
**Automatic only** means complaints sent to review or unassigned count as not
routed, and therefore wrong.

### 9 normalized categories (what the app uses)

| Method | Accuracy | Macro P | Macro R | Macro F1 |
|---|---|---|---|---|
| Baseline: always "Debt collection" | 5.78% | 0.64% | 11.11% | 1.21% |
| Keyword router v1, best guess | 33.72% | 64.54% | 33.51% | 42.26% |
| **Keyword router v2, best guess** | **65.51%** | **74.50%** | **66.24%** | **66.87%** |
| Keyword router v2, automatic only | 42.39% | 88.15% | 42.97% | 52.62% |
| ML second opinion (experimental) | 74.57% | 75.16% | 78.45% | 74.97% |

Automatic routing (router v2, review threshold 0.70) is correct **80.88%** of the
time and covers **52.41%** of complaints. The rest go to the review queue.
The ML model at its 0.60 threshold has 85.12% precision and 69.94% coverage.

### 18 original categories

| Method | Accuracy | Macro P | Macro R | Macro F1 |
|---|---|---|---|---|
| Baseline: always "Debt collection" | 5.78% | 0.32% | 5.56% | 0.61% |
| Keyword router v1, best guess | 21.19% | 50.14% | 22.96% | 25.97% |
| **Keyword router v2, best guess** | **48.17%** | **54.22%** | **46.30%** | **45.28%** |
| Keyword router v2, automatic only | 8.29% | 54.97% | 7.96% | 12.56% |
| ML second opinion (experimental) | 56.26% | 61.16% | 54.94% | 52.00% |

On 18 labels, the old and new names of the same product can't be told apart,
so validation never reached the 85% precision target. The router therefore
sends most complaints to review (automatic precision 82.69%, coverage 10.02%).

Per-category F1, confusion matrices (`results/final_confusion_*.csv`) and
threshold tables are in `results/final_evaluation_output.txt`. Validation logs:
`results/router_validation.txt`, `results/ml_validation.txt`.

**E-mail addresses (29 December).** An address such as "Email me at test@example.com" used to
count as the keywords "email" and "com" and could change the department. The router and the ML
second opinion now leave out addresses and the request to write to them. The dictionaries were
not trained again. Only one of the 519 held-out complaints contains such an address, and its
result is the same with every model, so the scores above did not change.

### Urgency detection (tested separately)

**Read this first.** The app now uses **version 3** (25 December 2026, last changed on 29 December 2026 and frozen since). It has **no fair
test score yet**: all three sets of 30 cases had been seen before it was written. The last
fair score belongs to version 2 (F1 23.5%, below). Version 3 needs 30 new cases, written by
the team without looking at its output.

| Set (30 cases each) | No negation handling, F1 | Version 2, F1 | Version 3, F1 |
|---|---|---|---|
| Set 1, seen during development | 86.5% | 96.8% | 100.0% |
| Set 2, seen during development | 78.9% | 96.8% | 100.0% |
| Set 3, fair for version 2, seen before version 3 | 100.0% | 23.5% | 100.0% |

The 100% values show that the known mistakes were fixed. They do **not** show how good
version 3 is on new complaints. To test it, save the new cases as
`dataset/urgency_test_cases_v3.csv` (columns `text` and `expected`), run
`evaluate_urgency.py` once, and report the result as it is.

**Change on 29 December.** The team saw urgent complaints marked Normal in the app. The
detector knew too few situations and mostly expected "my" or "our", so it missed "a
customer's identity documents are being used without permission". It now also covers other
people's accounts, lost cards and documents, blackmail, one-time codes, stuck money, blocked
accounts and approaching deadlines. The work used `dataset/urgency_development_cases.csv`:
149 sentences, 22 typed into the app and 127 written by Claude, which also set the labels.
It finds 70 of the 74 High ones (11 before) and raises no false alarm on the 75 Normal ones.
**This is development data, not a test score.**

**How version 3 works** (`urgency.py`):

- It keeps the phrase list of version 2 and adds **situations**: patterns for the same event
  in other words, such as "transferred money out of my account without my permission" (money
  taken without permission) or "gained access to my account" (account takeover).
- **Negation is narrower.** "My card was not stolen" is Normal. "The bank did not refund my
  stolen money" is High, because "not" belongs to "refund".
- News and questions do not count: "I read about fraud in the news", "What if my card is stolen?"
- It uses no machine learning. The app names the phrase or situation behind every High.

On a random sample of 6,000 real complaints from the training data, version 2 marks 23.3% as
High and version 3 marks 27.2%. These complaints have no urgency labels, so this shows how
often it fires, not how accurate it is. The sample was also used to remove false alarms.

#### Version 2 (23 December 2026, `urgency_v2.py`)

- It looks for a list of phrases in five groups: the writer says it is urgent, theft
  and fraud, losing a home or car, court and wages, and no access to money.
- Up to two filler words may stand inside a phrase, so "account hacked" also finds
  "account was hacked".
- A negation word earlier in the same clause cancels a phrase.
- A phrase does not count if it only names an office ("fraud department") or a
  finished problem ("foreclosure was cancelled").

**Main result: the final set, scored once with version 2**
(`dataset/urgency_test_cases_final.csv`, 15 High / 15 Normal)

| Method | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|
| Same phrases without negation handling | 56.7% | 100.0% | 13.3% | 23.5% |
| **Detector version 2** | **56.7%** | **100.0%** | **13.3%** | **23.5%** |

The detector raised no false alarms, but it found only 2 of the 15 urgent complaints.
A fixed phrase list misses urgent situations that are described in other words. For
example, it knows "unauthorized charges" but not "unauthorized purchases".

All 13 mistakes are urgent complaints marked Normal:

- "Someone transferred money out of my account without my permission this morning."
- "My house door was forced open and my belongings are missing."
- "Someone has taken control of my bank account and is withdrawing my savings."
- "My landlord has threatened to lock me out of my home tonight despite my valid tenancy agreement."
- "My payment card is missing and unauthorized purchases are appearing on it."
- "I received a court notice requiring a response by tomorrow regarding my property."
- "Someone has copied my identity and is taking loans in my name."
- "My vehicle's brakes failed while driving and the repair centre refuses to take responsibility."
- "My home has a major water leak and the electrical wiring is getting wet."
- "My salary was deposited into the wrong account and I cannot access the money needed for rent today."
- "A person is threatening to sell my house using forged ownership documents."
- "My insurance claim for an accident has been rejected and the appeal deadline is tomorrow."
- "Someone has gained access to my digital identity and is attempting to access my financial accounts."

How this set was made: the team supplied the 30 cases and their labels on 23 December
2026, after version 2 was finished. The cases had already been typed into the app
before the labelled list was sent, so the detector's output on them was visible. The
set was scored once, and the detector, cases and labels were not changed afterwards.

Prepared by Mahnoor Nadeem on 23 December 2026, using example complaints from ChatGPT.

**Development results of version 2.** Sets 1 and 2 were seen while improving it, so these
numbers show progress, not how well it does on new complaints:

| Set | Method | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| Set 1 | Same phrases without negation handling | 83.3% | 76.2% | 100.0% | 86.5% |
| Set 1 | Detector version 2 | 96.7% | 100.0% | 93.8% | 96.8% |
| Set 2 | Same phrases without negation handling | 73.3% | 65.2% | 100.0% | 78.9% |
| Set 2 | Detector version 2 | 96.7% | 93.8% | 100.0% | 96.8% |
| Set 2 | Version 1, scored once before any change | 56.7% | 60.0% | 40.0% | 48.0% |

- **Set 1** (`dataset/urgency_test_cases.csv`, 16 High / 14 Normal) was written
  after the first detector existed. Version 1 scored 93.3% accuracy on it.
- **Set 2** (`dataset/urgency_test_cases_2.csv`, 15 High / 15 Normal) was written by
  Claude (AI assistant) on 23 December 2026, before version 2. Its author had
  already seen the version 1 phrase list, so it was fresh but not blind.
- Labelling rule for set 2: High means money, identity or a home or car is at risk
  right now, or a legal deadline is close. Everything else is Normal.

**Version 2's two remaining mistakes on sets 1 and 2:**

- Missed: "I received a credit card I did not apply for and suspect fraud." The
  earlier "not" cancels "fraud".
- False alarm: "I read about unauthorized transactions in the news and want to know
  how you protect customers." The phrase is there, but nothing is at risk.

On a random sample of 6,000 real complaints from the Kaggle file, version 1 flagged
21.8% as urgent and version 2 flags 24.0%. This shows how often it fires, not how
accurate it is, because those complaints have no urgency labels.

### Two mistakes, and one improvement

- **Complaint 2491547:** really *Checking or savings account* (an inherited IRA at
  a bank). It was routed to *Money transfer* with 76% confidence, because of the
  words "beneficiary", "transactions" and "money".
- **Complaint 2505107:** really *Vehicle loan or lease*. It was routed to *Money
  transfer* with 85% confidence, because the complaint talks about "PayPal",
  "wallet", "transfer" and "password".
- **Improvement:** both errors come from general money words outweighing the
  product. A concrete fix is to cap how much one category can gain from generic
  terms that appear in many categories, or to add a small hand-written list of
  product anchor words ("IRA", "auto loan") with boosted weights. Either change
  must be tuned on validation data, not on the test set.

### Keyword router vs ML model

The ML model is about 8 macro-F1 points better on 9 categories. The keyword
router stays the decision maker because the assignment assesses it, and because
its every decision can be traced to listed keywords and weights. The app shows
the ML prediction next to it. When they disagree, that is a useful signal to
check the review queue.

## Setup (Windows, Python 3.12)

```powershell
cd C:\Complaint_Routing_Desk
py -3.12 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run the commands one at a time. Use a short folder path, because Windows path
limits can break the install. Every command calls the environment's own Python,
so there is no need to activate it.

The trained models are included in `models/`, so the app needs no training.

### Optional: retrain the models

This needs `cleaned_complaints.csv` (257 MB), which is supplied separately. Put it
in the `dataset/` folder first. Retraining takes 20–30 minutes on a laptop and
overwrites the files in `models/`.

```powershell
venv\Scripts\python.exe build_router.py
venv\Scripts\python.exe build_ml.py
```

The cleaned file can also be recreated from the Kaggle download with
`clean_dataset.py`.

## Run the app

```powershell
venv\Scripts\python.exe -m streamlit run app.py
```

Then open http://localhost:8501. Use `python -m streamlit`, because Windows
Application Control blocked `streamlit.exe` on our machine. Windows may also
block a scikit-learn file briefly the first time; running the command again
works. The look is set in `.streamlit/config.toml` (colors of Streamlit's own widgets)
and `static/theme.css` (everything else).

**First start:** the app asks you to create the admin account. There is no default password.
The admin adds other users on the Settings page. Reloading the browser page signs you out.

The menu is on the left. Integrations and Audit log are only for admins:

| Page | What it does |
|---|---|
| Dashboard | Key numbers, escalation alert, complaints by department, daily and weekly trend, live activity, latest high-priority complaints |
| Analyze complaint | Enter a complaint (or pick an example) to get a routing slip: the category, confidence, the deciding words highlighted in the text, keyword weights, urgency and the ML second opinion |
| Review queue | Confirm or correct uncertain complaints; urgent ones are listed first |
| Complaint inbox | Search by ticket ID or words; filter by status, department, agent, priority, overdue or possible duplicates. Open a complaint to start, resolve or close it, assign it, change its priority, add notes, mark it as a duplicate and see its history |
| Customer page | What customers see (`/support`): topics, common questions and the chat window. **Open customer page** in the menu opens it in a new tab. It works without signing in, see below |
| Urgent cases | Open high-priority and overdue complaints, most urgent first |
| Analytics | Trends, departments, agents, response targets, PDF and CSV reports |
| Integrations | Zendesk connection test, tickets with both IDs, delivery status with retry, log of all or only failed requests |
| Audit log | Who did what, and when |
| Settings | Own password; for admins also users, response targets, backup and restore |
| How it works | Method, model details, final results and the category mapping |

### Rules of the support desk

- **Status:** In Review → New → Assigned → In Progress → Resolved → Closed. The department must
  be decided before work can start. A finished complaint can be reopened.
- **Response targets:** 30 minutes for High and 24 hours for Normal. Starting work stops the
  clock. They are demonstration values that an admin can change, not commitments of any bank.
  Complaints saved before 25 December 2026 have no target.
- **Priority** starts as the detector's result. Staff can change it, and the detector's own
  result is kept.
- **Duplicates** are suggested when two texts share many words with similar weights (cosine of at
  least 0.5, our own code). A person decides.
- **Masking:** card, account, ID and phone numbers, e-mail addresses, and values after words like
  CVV or password are hidden before saving. It knows common formats only, so never type real ones.
- **Passwords** are stored as salted scrypt hashes. Five wrong tries lock an account for 5 minutes.
- The database file itself is not encrypted, so anyone who can open the folder can read it.

### Customer chat

Customers open http://localhost:8501/support, or the link under the sign-in form.
The **Chat with us** button at the bottom right opens the chat window over the page. While the window is
closed, the button shows how many new replies there are.

1. The customer describes the problem. If the router is not confident enough, the assistant asks
   which product it is about. If the text does not say, it asks when it happened and what the
   customer wants. Urgent complaints skip those last two questions.
2. The customer checks the text and sends it. The answers are part of the complaint text, so the
   router and the urgency detector read them like any other sentence.
3. The customer gets a complaint number and a tracking code. Both are needed to open the complaint again,
   because the number alone is easy to guess. They stay at the top of the chat window until the page is closed or refreshed.
4. Staff see the complaint in the inbox and can reply there. The reply appears in the chat and counts as
   the first response. The filter **Customer is waiting** shows complaints whose last message is
   from the customer. An urgent later message raises the priority to High.

The assistant (`chatbot.py`) follows fixed rules. It is not a language model, so it cannot answer general
questions. Nobody signs in to the chat, so it accepts at most 20 new complaints per hour. The tracking
code is stored only as a hash and cannot be shown again. If a customer lost it, or the complaint was made on the
Analyze page, staff can make a new code in the inbox (**Tracking code for the customer**). If Zendesk is connected, chat complaints become
tickets with the tag `customer_chat`, but the later chat messages stay in ResolveIQ.

## Zendesk integration (optional)

`ZENDESK_SETUP.md` explains how to connect an account and which complaints are sent.

- `zendesk.py` signs in with an OAuth client (client credentials) and makes the REST calls.
- `tickets.py` decides when a ticket is made, stores its ID and status in `complaints.db`,
  retries temporary failures and writes the activity log.
- Retries do not create duplicate tickets: each complaint has one row per account, and a
  repeat first searches for the ticket by external ID, then reuses the idempotency key.
- The secret is kept in `.streamlit/secrets.toml`, which git ignores. It is never logged.
- The router knows nine US consumer-finance categories, such as "Checking or savings
  account". It has no telecom or e-commerce categories, so it sends its real ones.

## Run the tests and evaluations

The 182 automated tests:

```powershell
venv\Scripts\python.exe -m pytest -v
```

GitHub also runs these tests after every push (`.github/workflows/tests.yml`).

Urgency on the sets of 30 cases:

```powershell
venv\Scripts\python.exe evaluate_urgency.py
```

Final results on the 519 held-out complaints. This needs `cleaned_complaints.csv`
in `dataset/` and rewrites the `final_*` files in `results/`:

```powershell
venv\Scripts\python.exe evaluate_final.py
```

The tests cover preprocessing, routing, decisive keywords, confidence, ties,
review, unassigned, empty and invalid input, the category mapping, the
stolen/not-stolen urgency cases, negation scope, the version 2 and 3 urgency rules, SQLite persistence, the review
queue, case work, accounts, masking, duplicates, reports, backups, the customer chat, the pages themselves, upgrading an old database, and the Zendesk connection (against a local stand-in,
so no account is needed).

## Limitations

- The router's automatic decisions are right about 81% of the time on the test
  set. Validation suggested 86%. Half the complaints still need a person.
- Mapping three legacy products relies on the CFPB `Sub-product` field. For
  four rows the mapping is our own judgment (see above).
- "Checking or savings account" (F1 0.53), "Credit card or prepaid card" (0.53) and
  "Debt collection" (0.55) are the router's weakest normalized categories.
- Urgency version 3 has no fair test score yet. It still only knows listed phrases and
  situations, so it misses events told in other ways, and words such as "fraudulent" can
  raise a false alarm. "Normal" does not mean a complaint is safe to leave: a person
  should still read it.
- The router's thresholds were not changed: 70% was already the best choice on the
  validation data for the 85% precision target. Tuning them on the test set would not be fair.
- Internet, SIM, parcel and e-commerce complaints are outside the router's nine categories.
- The test set is evenly spread across categories, unlike real complaint traffic.
  Real-world accuracy would weight the large categories more.

## Project files

| File | Purpose |
|---|---|
| `app.py`, `app_pages/`, `ui_shared.py` | Streamlit app (entry point, pages, shared helpers) |
| `chatbot.py`, `chat_widget.py`, `chats.py` | Customer chat: the assistant's rules, the chat window, and the storage |
| `ui_design.py`, `static/` | Look of the app: drawing helpers, styles and logo |
| `router.py`, `text_processing.py`, `models/router_*.json` | Keyword router v2 and its dictionaries |
| `build_router.py` | Learns the dictionaries and thresholds (development data only) |
| `ml_model.py`, `build_ml.py`, `models/ml_*.joblib` | Experimental ML second opinion |
| `urgency.py`, `urgency_v2.py` | Urgency matcher used by the app (version 3), and version 2 for comparison |
| `database.py` | SQLite storage, review queue, automatic upgrade of old databases |
| `cases.py`, `case_view.py` | Status, assignment, priority, notes, response targets, audit log, and the case screen |
| `accounts.py`, `session.py` | User accounts, roles, sign-in |
| `privacy.py`, `duplicates.py` | Masking of sensitive details, similar complaints |
| `reports.py`, `backup.py` | CSV and PDF reports, backup and restore |
| `zendesk.py`, `tickets.py` | Optional Zendesk connection: REST calls, ticket queue, retries and activity log |
| `category_mapping.py`, `category_mapping.csv` | 18 → 9 label mapping |
| `clean_dataset.py`, `prepare_evaluation_set.py` | Data cleaning and the held-out set |
| `evaluate_final.py`, `evaluate_urgency.py` | Final evaluations |
| `dataset/urgency_test_cases.csv`, `dataset/urgency_test_cases_2.csv`, `dataset/urgency_test_cases_final.csv` | Urgency test cases: sets 1 and 2, and set 3 (the final set of version 2) |
| `dataset/urgency_development_cases.csv` | Sentences used to improve urgency version 3. Development data only |
| `router_v1.py`, `category_keywords.py` | Version 1 router (hand-written lists), used for comparison and tests |
| `experiments/` | Validation-only experiments |
| `tests/` | Automated tests |
| `HANDOVER.md`, `MANIFEST.md`, `ZENDESK_SETUP.md` | Handover notes, the complete file list, and the Zendesk steps |

## AI use disclosure

We used two AI assistants, ChatGPT and Claude, for assistance during the development,
debugging, testing and documentation of this project.

- **ChatGPT** was used throughout the project for planning and technical guidance,
  developing and refining the initial keyword-based routing approach, writing and
  troubleshooting Python scripts, analysing routing errors and evaluation results,
  exploring machine-learning approaches, interpreting performance metrics, improving
  the Streamlit application, and preparing project documentation and handover
  instructions.
- **Claude** was used on 17–19 December 2026. It reviewed the existing project and
  wrote a substantial part of the current version, including the version 2 keyword
  router and its training script, the ML second opinion, category mapping, review
  queue, redesigned application pages, automated tests and evaluation scripts. It
  also fixed bugs, ran tests and evaluations, and prepared the README and handover
  documents.
- **Claude** was used again on 23 December 2026 for urgency detector version 2, the
  redesign and the Zendesk connection, and on 25 December 2026 for the third version of
  the app. On 25 December it wrote the code of urgency detector version 3, the inbox and
  case work, response targets, sign-in and roles, audit log, analytics, reports, duplicate
  detection, masking, backups and their tests. The feature list came from a review that
  the team supplied. On 26 December 2026 it wrote the customer chat and its tests, at the
  request of the team. On 29 December 2026 it added more situations to urgency detector
  version 3, after the team reported urgent complaints marked Normal, and wrote 127 of the
  149 development sentences used for that work. The same day it fixed five faults that the team
  found while testing the app, and added tests for them.

The team made the key project decisions, including retaining the weighted keyword
router as the main routing method, presenting the ML model only as a second opinion,
and approving the category-normalization approach.

The application does not use an external AI service at runtime. Routing and urgency
detection run locally using the project's own code. The ML second opinion is a
scikit-learn model trained locally on the project dataset, not a pretrained model.
If Zendesk is connected, it only receives the finished result.

## Team

CIC-401 NLP, Group 6

| Name | Roll number |
|---|---|
| Syeda Maham Ikram | 23SP-101-CS |
| Mahnoor Nadeem | 23SP-065-CS |

## Work Distribution

- **Syeda Maham Ikram (23SP-101-CS):** Data cleaning, keyword router, routing evaluation and Analyze page.
- **Mahnoor Nadeem (23SP-065-CS):** Urgency detection, urgency testing, review queue, customer chat and Zendesk.
