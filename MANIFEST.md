# Package manifest

ResolveIQ: Intelligent Complaint Routing Desk, CIC-401 NLP, Group 6: Syeda Maham Ikram (23SP-101-CS) and
Mahnoor Nadeem (23SP-065-CS).

The handover package is two files:

| File | Size | Contents |
|---|---|---|
| `Complaint_Routing_Desk_Final.zip` | about 49 MB | The complete runnable project: 98 files in one `Complaint_Routing_Desk` folder |
| `cleaned_complaints.csv` | 257 MB | Cleaned dataset, supplied separately. Copy it into `dataset/` to retrain or to run `evaluate_final.py` |

SHA-256 of `cleaned_complaints.csv`, to check the copy arrived intact:
`c9f526a5ed1d1de961348945333c20eb8821b47548f6f7007a3dae6d2bdf5f63`

## Complete list of files in the ZIP

### App and router (41 files)

| File | Size | Purpose |
|---|---|---|
| `app.py` | 2 KB | App entry point |
| `ui_shared.py` | 10 KB | Shared app helpers; loads the models once |
| `ui_design.py` | 7 KB | Drawing helpers for the look of the app |
| `static/theme.css` | 10 KB | Styles |
| `static/logo.svg` | 1 KB | Logo |
| `static/archivo.woff2` | 90 KB | Archivo font |
| `static/archivo-LICENSE.txt` | 5 KB | License of the Archivo font (SIL Open Font License 1.1) |
| `app_pages/dashboard.py` | 6 KB | Dashboard page |
| `app_pages/analyze.py` | 6 KB | Analyze complaint page |
| `app_pages/review.py` | 3 KB | Review queue page |
| `app_pages/inbox.py` | 4 KB | Complaint inbox page |
| `app_pages/urgent.py` | 2 KB | Urgent cases page |
| `app_pages/analytics.py` | 6 KB | Analytics page and reports |
| `app_pages/audit.py` | 2 KB | Audit log page |
| `app_pages/settings.py` | 8 KB | Settings page |
| `app_pages/integrations.py` | 8 KB | Integrations page (Zendesk) |
| `app_pages/about.py` | 4 KB | How it works page |
| `app_pages/support.py` | 2 KB | Customer page with topics, questions and the chat |
| `chat_widget.py` | 3 KB | The chat window and its button |
| `chatbot.py` | 14 KB | Customer chat assistant (fixed rules) |
| `chats.py` | 6 KB | Customer chat storage, tracking codes and replies |
| `router.py` | 5 KB | Keyword router version 2 (the assessed method) |
| `text_processing.py` | 2 KB | Text cleaning and phrase extraction |
| `urgency.py` | 24 KB | Urgency detection with negation, version 3 |
| `urgency_v2.py` | 4 KB | Urgency detection version 2, for comparison |
| `cases.py` | 11 KB | Status, assignment, notes, response targets, audit log |
| `case_view.py` | 8 KB | The case screen in the inbox |
| `accounts.py` | 7 KB | User accounts and passwords |
| `session.py` | 3 KB | Sign-in screens |
| `privacy.py` | 2 KB | Masking of sensitive details |
| `duplicates.py` | 2 KB | Finds similar complaints |
| `reports.py` | 5 KB | CSV and PDF reports |
| `backup.py` | 3 KB | Database backup and restore |
| `database.py` | 10 KB | SQLite storage and review queue |
| `zendesk.py` | 10 KB | Zendesk settings and REST calls (optional) |
| `tickets.py` | 15 KB | Zendesk ticket queue, retries and activity log |
| `ml_model.py` | 1 KB | Loads the ML second opinion |
| `category_mapping.py` | 5 KB | 18 to 9 category mapping |
| `category_mapping.csv` | 3 KB | The same mapping as a table |
| `router_v1.py` | 3 KB | Version 1 router, used by tests and the final comparison |
| `category_keywords.py` | 5 KB | Version 1 keyword lists |

### Models (4 files)

| File | Size | Purpose |
|---|---|---|
| `models/router_9.json` | 993 KB | APP: router dictionaries and settings, 9 categories |
| `models/ml_9.joblib` | 16.5 MB | APP: TF-IDF vectorizer and classifier, 9 categories |
| `models/router_18.json` | 1.3 MB | Final evaluation: router, 18 categories |
| `models/ml_18.joblib` | 30.3 MB | Final evaluation: vectorizer and classifier, 18 categories |

### Dataset (6 files)

| File | Size | Purpose |
|---|---|---|
| `dataset/evaluation_30.csv` | 598 KB | 519 held-out test complaints |
| `dataset/urgency_test_cases.csv` | 2 KB | 30 urgency test cases (set 1) |
| `dataset/urgency_development_cases.csv` | 11 KB | 149 sentences used to improve urgency version 3 |
| `dataset/urgency_test_cases_2.csv` | 2 KB | 30 urgency test cases (set 2) |
| `dataset/urgency_test_cases_final.csv` | 3 KB | 30 urgency test cases labelled by the team (set 3) |
| `dataset/dev_split.csv` | 3.1 MB | Training/validation split |

### Settings and documents (10 files)

| File | Size | Purpose |
|---|---|---|
| `MANIFEST.md` | - | This file list |
| `README.md` | 20 KB | Project documentation and results |
| `HANDOVER.md` | 7 KB | Handover notes and setup steps |
| `ZENDESK_SETUP.md` | 3 KB | How to connect a Zendesk account |
| `.streamlit/secrets.toml.example` | 1 KB | Empty example of the Zendesk settings file |
| `requirements.txt` | 1 KB | Package versions to install |
| `pytest.ini` | 1 KB | Test settings |
| `.streamlit/config.toml` | 1 KB | App theme |
| `.gitignore` | 1 KB | Files that git leaves out |
| `.gitattributes` | 1 KB | Keeps git from changing line endings |

### Training, evaluation and tests (18 files)

| File | Size | Purpose |
|---|---|---|
| `clean_dataset.py` | 1 KB | Creates the cleaned dataset from the Kaggle file |
| `prepare_evaluation_set.py` | 1 KB | Created the held-out set |
| `build_router.py` | 11 KB | Learns the router dictionaries |
| `build_ml.py` | 6 KB | Trains the ML model |
| `evaluate_final.py` | 9 KB | Final evaluation |
| `evaluate_urgency.py` | 3 KB | Urgency evaluation |
| `experiments/router_variants.py` | 3 KB | Validation-only experiment |
| `tests/test_v1_router_urgency_db.py` | 5 KB | Automated tests |
| `tests/test_v2_router_mapping_review.py` | 7 KB | Automated tests |
| `.github/workflows/tests.yml` | 1 KB | Runs the tests on GitHub after every push |
| `tests/test_zendesk.py` | 10 KB | Automated tests for the Zendesk connection |
| `tests/fake_zendesk.py` | 5 KB | Local stand-in for Zendesk used by the tests |
| `tests/test_urgency_v2.py` | 2 KB | Automated tests for the urgency rules of version 2 |
| `tests/test_urgency_v3.py` | 3 KB | Automated tests for urgency version 3 |
| `tests/test_cases.py` | 10 KB | Automated tests for case work, accounts, masking, reports and backups |
| `tests/test_app.py` | 5 KB | Automated tests of the pages |
| `tests/test_chat.py` | 9 KB | Automated tests for the customer chat |
| `tests/conftest.py` | 1 KB | Keeps the tests away from the real database |

### Saved results (19 files)

| File | Size | Purpose |
|---|---|---|
| `results/build_ml_log.txt` | 2 KB | Saved result or log |
| `results/build_router_log.txt` | 4 KB | Saved result or log |
| `results/final_confusion_ml_18.csv` | 2 KB | Saved result or log |
| `results/final_confusion_ml_9.csv` | 1 KB | Saved result or log |
| `results/final_confusion_router_v2_18.csv` | 2 KB | Saved result or log |
| `results/final_confusion_router_v2_9.csv` | 1 KB | Saved result or log |
| `results/final_evaluation_output.txt` | 10 KB | Saved result or log |
| `results/final_evaluation_summary.csv` | 1 KB | Saved result or log |
| `results/final_predictions.csv` | 142 KB | Saved result or log |
| `results/final_run_console.txt` | 10 KB | Saved result or log |
| `results/ml_validation.txt` | 2 KB | Saved result or log |
| `results/round1_2026-12-17/ml_evaluation_output.txt` | 4 KB | Round 1 result (record) |
| `results/round1_2026-12-17/ml_predictions.csv` | 34 KB | Round 1 result (record) |
| `results/round1_2026-12-17/router_evaluation_output.txt` | 5 KB | Round 1 result (record) |
| `results/round1_2026-12-17/router_predictions.csv` | 623 KB | Round 1 result (record) |
| `results/router_validation.txt` | 4 KB | Saved result or log |
| `results/router_variants.txt` | 1 KB | Saved result or log |
| `results/test_output.txt` | 3 KB | Saved result or log |
| `results/urgency_evaluation_output.txt` | 3 KB | Saved result or log |

There is no separate vectorizer file: each `.joblib` file holds both the TF-IDF
vectorizer and the classifier.

## Not in the ZIP

| Item | Why |
|---|---|
| `dataset/cleaned_complaints.csv` | Supplied separately because of its size |
| `dataset/Consumer_Complaints.csv` (414 MB) | Raw Kaggle download, only needed to recreate the cleaned file. Link in `README.md` |
| `venv/` and the Python packages | A virtual environment only works on the computer that made it. The setup commands install the packages |
| `.streamlit/secrets.toml` | Holds the private Zendesk secret. Must never be shared |
| Cache folders | Recreated automatically |
| `complaints.db` | Held only old test entries. The app creates a new empty one |
| `backups/`, `*_backup.py`, empty `src/` and `assets/` | Old versions and empty folders |
| `evaluate_router.py`, `evaluate_heldout.py`, `train_ml_model.py` | Round 1 scripts, replaced by `evaluate_final.py` and `build_ml.py` |
| `analyze_*.py`, `inspect_*.py`, `discover_*.py`, `check_vehicle_phrases.py`, `inspection_result.txt`, and the `test_*.py` scripts from the main folder | Old one-off version 1 scripts. The real tests are in `tests/` |

## Requirements

- Windows with **Python 3.12** (64-bit), the only version tested.
- Internet for the install. After that the app works offline.
- No environment variables, API keys or passwords, unless you connect Zendesk (`ZENDESK_SETUP.md`).
- A project folder path shorter than about 90 characters, such as `C:\Complaint_Routing_Desk`.
- Setup commands are in `HANDOVER.md`. Run them from inside the project folder.

No code contains an absolute path. The original computer's path appears only as
text in two logs: `results/test_output.txt` and `results/build_router_log.txt`.
