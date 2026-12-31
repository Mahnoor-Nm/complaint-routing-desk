# Handover notes for Mahnoor

Hi Mahnoor, this note covers how to run the project and what changed. The full
details are in `README.md`.

**Team (CIC-401 NLP, Group 6)**

| Name | Roll number |
|---|---|
| Syeda Maham Ikram | 23SP-101-CS |
| Mahnoor Nadeem | 23SP-065-CS |

## 1. What you received

You should have **two files**:

| File | Size | What it is |
|---|---|---|
| `Complaint_Routing_Desk_Final.zip` | about 49 MB | The complete runnable project |
| `cleaned_complaints.csv` | 257 MB | The cleaned dataset, supplied separately because of its size |

**Inside the ZIP:** the app, the trained models (`models/`), settings
(`.streamlit/`, `requirements.txt`), the styles and logo (`static/`), the tests, the
training and evaluation scripts, the saved results, the documents, and five small
dataset files: `evaluation_30.csv`, `urgency_test_cases.csv`,
`urgency_test_cases_2.csv`, `urgency_test_cases_final.csv` and `dev_split.csv`.
`MANIFEST.md` lists every file.

**Do you need `cleaned_complaints.csv`?**

| Task | ZIP only | Also needs the CSV |
|---|---|---|
| Run and demo the app | Yes | |
| Run the 182 tests and the urgency evaluation | Yes | |
| Reproduce the final evaluation (`evaluate_final.py`) | | Yes |
| Retrain (`build_router.py`, `build_ml.py`) | | Yes |

The Python packages are not inside the ZIP. Step 4 below installs them from the
internet, using the exact main versions in `requirements.txt`.

## 2. Get it running

1. Install **Python 3.12** (64-bit) from python.org.
2. Extract the ZIP into `C:\`. This gives you one folder, `C:\Complaint_Routing_Desk`.
   Another place is fine, but keep the path short: a very long path makes the install fail.
3. Optional: copy `cleaned_complaints.csv` into `C:\Complaint_Routing_Desk\dataset\`.
4. Open PowerShell and run these commands one at a time:

```powershell
cd C:\Complaint_Routing_Desk
py -3.12 -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe -m pytest -v
venv\Scripts\python.exe -m streamlit run app.py
```

All 182 tests should pass, and the app opens at http://localhost:8501. On the first start it
asks you to create the admin account. Press
Ctrl+C in PowerShell to stop it. If Windows blocks a file the first time, run
the command again.

With the CSV in place, you can reproduce the final evaluation:

```powershell
venv\Scripts\python.exe evaluate_final.py
```

Or retrain, which takes 20–30 minutes and overwrites the files in `models/`:

```powershell
venv\Scripts\python.exe build_router.py
venv\Scripts\python.exe build_ml.py
```

## 3. Demo script (about 3 minutes)

Sign in first. The pages are in the menu on the left.

1. **Analyze complaint:** click the example **Stolen card**, then **Analyze complaint**.
   A routing slip appears.
   - It shows the category, the confidence with a mark at the 70% needed to route,
     and a stamp. Here the stamp is **Needs review**, because confidence is about 31%.
   - The deciding words are highlighted in the text, and **Decisive keywords and
     their weights** shows *why*.
   - Urgency shows **High** (the phrases "stolen" and "unauthorized transactions").
   - **ML second opinion** says whether it agrees.
2. Try the example **Card NOT stolen**. Urgency is **Normal**, because the negation
   is detected, and "stolen" is struck through in the text.
3. Try **Unclear**. There is too little evidence, so it is stamped **Unassigned** and
   goes to the review queue.
4. **Review queue:** pick a complaint, choose the **Department**, then **Save
   decision**. It moves out of the queue and gets the status **New**.
   **Complaint inbox:** open it there, assign it, press **Start work**, add a note, then **Resolve**.
5. **Integrations** (optional): shows the Zendesk connection, tickets and activity log. To
   connect an account, follow `ZENDESK_SETUP.md`. Never show `secrets.toml` in the video.
6. **Customer chat:** choose **Open customer page** in the menu, press **Chat with us** and report a sample
   problem. Reply to it from the **Complaint inbox**, and the reply appears in the chat within a few seconds.
7. **Dashboard:** one tray per department, the trend and the live activity.
   **Analytics:** download the PDF report. Stop and restart the app: everything is still there.
8. **How it works:** the method, the final results, and the 18 → 9 category mapping.

None of the five examples is confident enough to be routed automatically. To show the
**Routed** stamp, find a complaint that reaches 70% before you record.

To trace a result in code for the individual demo, follow:
`router.py → KeywordRouter.route()` → `score()` (adds up the keyword weights) →
`confidences()` (softmax) → `decide()` (the assigned/review/tie/unassigned rules).

## 4. Where to change things

| You want to… | Edit |
|---|---|
| Add urgency phrases, filler words or negation words | `urgency.py`, then run the tests and `evaluate_urgency.py` |
| Change how keyword weights are learned | `build_router.py`, then run it again |
| Change the label mapping | `category_mapping.py` (keep the reasons in `NOTES`) |
| Change the look of the app | `.streamlit/config.toml` (widget colors) and `static/theme.css` (everything else) |
| Change what the chat assistant asks or says | `chatbot.py` |
| Change a page | `app_pages/<page>.py` |

After a change, run `venv\Scripts\python.exe -m pytest -v`. If you change a model, **don't**
look at the 519 test complaints while tuning. Tune on the validation split only
(`build_router.py` does this for you).

## 5. Things to know

- The keyword router makes every decision. The ML model is only a labelled
  second opinion, because the assignment assesses the keyword router.
- Older versions of the app and old analysis scripts are not in the ZIP. Xange
  still has them in the original project folder.
- To clear all data: close the app and delete `complaints.db`. A new, empty one is created on
  the next start. This also deletes the user accounts.
- Forgotten password: an admin can reset it on the Settings page. If the only admin forgets
  it, nobody can, so keep a second admin account.

## 6. Still to do before submission (due 31 Dec 2026, 11:59 PM PKT)

- [x] Add the Kaggle dataset URL, version and license to `README.md`
- [x] Add team names, roll numbers and the AI-use disclosure to `README.md`
- [x] Fill in the Work Distribution section in `README.md` and in this file
- [ ] Each person records a 4–6 minute demo of their own part
- [x] After filling in Work Distribution, make a new ZIP for submission. Leave out `venv/`, the cache
      folders, `cleaned_complaints.csv`, `complaints.db` and **`.streamlit/secrets.toml`** (it holds
      the Zendesk secret).

## 7. AI use disclosure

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

## 8. Work Distribution

- **Syeda Maham Ikram (23SP-101-CS):** Data cleaning, keyword router, routing evaluation and Analyze page.
- **Mahnoor Nadeem (23SP-065-CS):** Urgency detection, urgency testing, review queue, customer chat and Zendesk.
