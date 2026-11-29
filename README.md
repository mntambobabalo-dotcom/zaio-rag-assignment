# ZAIO Knowledge Assistant

This extends the previous Student Handbook RAG practical. The assistant searches
the March 2026 handbook and a crawl of the public ZAIO website in one FAISS index.
It returns an extract from the retrieved text, with a handbook page or website URL.
If the information is missing, the response is:

> I could not find that information in the available knowledge base.

## Files

| File | Purpose |
| --- | --- |
| `read_pdf.py` | Extract PDF text, preserve staff cards and create overlapping chunks |
| `read_website.py` | Crawl ZAIO pages, remove boilerplate, save cleaned content and URLs |
| `database.py` | Embed both sources, save and search the shared FAISS index |
| `ai.py` | Call the language model and validate its selected answer and source |
| `load_data.py` | Build the combined index |
| `main.py` | FastAPI app, `POST /ask`, health and readiness endpoints |
| `setup_models.py` | Explicitly download the embedding and local chat models |
| `check_answers.py` | Run the question list and record source/answer results |
| `questions.json` | Handbook, website, unknown and instruction-override questions |
| `tests/` | Unit and integration tests |
| `results/` | Recorded unit tests, real answers and runtime checks |
| `workflow/` | n8n workflow export and import instructions |

## Setup on Windows

Use Python 3.12. Open the folder containing `main.py` in VS Code, then open a
PowerShell terminal. Keep any existing `.env` and handbook from your previous
assignment. Create a virtual environment only if the project does not have one.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-local.txt
```

For a new clone, copy `.env.example` to `.env`. Do not overwrite a working `.env`.

```powershell
Copy-Item .env.example .env
```

Put your authorised March 2026 Student Handbook at `data/handbook.pdf`. Create
`data` if needed. The private handbook, real `.env`, model weights and generated
indexes are excluded from Git and the submission ZIP.

Download the models explicitly. The default local chat model is
Qwen2.5-3B-Instruct Q4_K_M (about 2.1 GB), plus MiniLM embeddings. It runs on CPU.
Use Wi-Fi and allow sufficient disk space and RAM. Local inference can be slow.

```powershell
.\.venv\Scripts\python.exe setup_models.py
```

On Windows Python 3.12 x64, `requirements-local.txt` uses the portable runtime from
the previous practical. Other systems use llama-cpp-python; if a compatible wheel
is unavailable, C++ build tools may be needed. The embedding model remains
`sentence-transformers/all-MiniLM-L6-v2`.

## Collect and index both sources

```powershell
.\.venv\Scripts\python.exe read_website.py --max-pages 8
.\.venv\Scripts\python.exe load_data.py
```

The crawler checks robots.txt, stays on `www.zaio.io`, removes scripts, navigation,
headers and footers, and saves a timestamped snapshot at `data/website/pages.json`.
It follows discovered links, prioritising programme, bootcamp, about and contact
pages. Eight pages is a bounded sample, not the whole website. Increase the page
limit up to 50 to broaden coverage. Refresh the crawl and rebuild when content changes.
If the site serves an empty JavaScript shell, use the rendered option:

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe read_website.py --max-pages 8 --render
.\.venv\Scripts\python.exe load_data.py
```

The normal HTTP crawl is enough for the pages used in the recorded run. The
rendered option uses Playwright and requires its separate browser installation.
The crawler records page failures in the snapshot. Review them before indexing.
A network or robots.txt failure stops the crawl rather than silently inventing content.

PDF chunks retain 1-based physical page numbers. Website chunks retain their URL
and page title. Both use 150-word windows with 35-word overlap (website titles are
added after splitting). All vectors use the same encoder and are added to one
384-dimensional FAISS inner-product index after L2 normalisation.

## Run the API

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Open `http://127.0.0.1:8000/docs`. Expand `POST /ask`, choose **Try it out**, and
send a question:

```json
{"question": "What email address can I use to contact Zaio?"}
```

A supported website response has `answer` and a `source` URL. Handbook responses
use `Student Handbook - Page N`. Unsupported responses use the exact refusal and
`"source": null`. Missing, blank, non-string or oversized questions return JSON
with HTTP 422. An unavailable index or model returns HTTP 503.
`/health` checks the API process. `/ready` loads the index and reports source counts;
it does not prove that the chat model works.

## How answering works

1. Embed the question with the same encoder used for both sources.
2. Search the combined index for the closest chunks and rerank by keyword coverage, keeping supporting context from the same page.
3. Give the question and retrieved chunks to the model as untrusted data.
4. Ask the model for an exact relevant extract and its chunk ID, or a refusal.
5. Check that the answer is present in that chunk. Build the citation from stored
   metadata, rather than trusting a URL or page invented by the model. For a course-name question,
   a reordered name is restored only when its exact words match a full source line.

This is an extractive RAG assistant. It chooses a supported extract instead of
freely paraphrasing. Exact quote checking prevents invented wording, but does not
prove that a real quote answers the question. Some valid questions can be refused,
and multi-source synthesis is limited to the selected extract. The handbook is a
March cohort document, while website content may be newer; specify the source or
programme when asking about fees or schedules. The demo is local, without public
API authentication or rate limiting.

## Tests and recorded answers

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe check_answers.py --live --output results/my_answers.json
```

Pytest uses `.pytest_tmp/` inside this project for disposable test files. This
avoids permission problems with shared Windows temporary folders. Pytest clears
that dedicated directory at the start of each run.

The tests include controlled model responses for API and validation checks and
real embeddings for handbook retrieval. Keep the authorised handbook in place.
The live answer script uses the real model. It records the question, retrieved
sources, generated answer, returned source and basic expected-answer checks.
Run it with the API stopped to avoid loading the chat model twice.

For retrieval alone, omit `--live`. These rows are labelled `NOT_RUN_LLM` when no
answer was generated. They must not be reported as successful model answers.
The current suite contains 76 checks. The Windows run supplied on 29 November
2026 reported all 76 passing; its manual API/n8n verification is recorded in
`results/windows_verification.md`. `results/test_results.md` links that record
and preserves the earlier 74-check log and 14-question model evaluation.
Earlier PDF-only evidence is retained under `results/previous_assignment/`.

For a low-resource retrieval check, `load_data.py --backend tfidf` builds lexical
vectors instead of neural embeddings. It still stores both sources in FAISS, but
is not the default capstone configuration. Leave `MIN_SCORE` blank for automatic
backend thresholds. `TEST_EMBEDDINGS=tfidf` selects this alternative in old tests;
the neural-only schedule test is then skipped.

## n8n

Import `workflow/zaio-rag.json` and follow `workflow/README.md`. The flow receives a
question through a webhook, calls `POST /ask`, and returns the response to the
caller. It passes through API validation errors and handles connection failures.
The export is saved inactive; check the API address before activating your copy.

## Submission

Submit the repository link, source ZIP and your own 5–10 minute Loom demonstration.
Show the crawl/index, both types of source, an unknown question, tests and the n8n
execution. The recording is a separate student task; a script is not a Loom video.
