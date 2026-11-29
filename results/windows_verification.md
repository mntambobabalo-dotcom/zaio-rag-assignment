# Windows verification — 29 November 2026

This records the Windows test output supplied by the student and the API/n8n
screenshots reviewed during the local verification session. It is a manual
verification record, not a newly generated full-suite log.

## Automated tests

The reported result from the Windows project terminal was:

```text
76 passed in 258.47s (0:04:18)
```

The suite now includes two regression checks for a blank or whitespace-only
`LLM_BASE_URL`. Pytest uses a dedicated `.pytest_tmp/` directory inside the project
to avoid the Windows temporary-folder permission error encountered during setup.

The earlier 74-check run remains unchanged in `unit_tests.txt`. Its environment
and original question evaluation are documented in `test_results.md`; those
historical records are not the latest Windows run.

## Manually observed responses

| Interface | Question | Observed answer | Observed source |
| --- | --- | --- | --- |
| FastAPI `POST /ask` | According to the student handbook, what are the total bootcamp fees? | Total Fees: R 29,950 | Student Handbook - Page 16 |
| Published n8n webhook | What is the capital of Japan? | I could not find that information in the available knowledge base. | Empty in the PowerShell display, consistent with the API's null refusal source |
| Published n8n webhook | What email address can I use to contact Zaio? | hello@zaio.io | https://www.zaio.io/contact |

The handbook API screenshot showed HTTP 200. The published n8n requests returned
the displayed responses to PowerShell without its earlier HTTP error output.
The n8n flow received the question, called the Python API and returned the result.

## n8n timeout

The first supported n8n request timed out after 120,000 ms. The HTTP Request
node timeout was increased to 1,800,000 ms (30 minutes), and the workflow was
republished. The supported website response above was then observed. This raises
the waiting limit; it does not make local inference faster. No precise inference
latency was collected for that final request.

## Submission status

Source, dependencies, README, tests, recorded question results and the n8n export
are present in the repository. The required 5–10 minute Loom recording and the
Classroom submission have not yet been confirmed complete.
