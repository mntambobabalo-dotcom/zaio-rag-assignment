# n8n setup

`zaio-rag.json` is an inactive workflow export. It accepts a JSON question,
posts it to the Python API and returns the API's answer and source to the caller.
No email account or messaging credentials are required.

1. Start the Python API and check `http://127.0.0.1:8000/ready`.
2. Open your n8n editor and choose **Import from File**. Select `zaio-rag.json`.
3. Open **Ask RAG API** and check its URL. With both programs on the same computer,
   use `http://127.0.0.1:8000/ask`. From Docker Desktop, use
   `http://host.docker.internal:8000/ask` and start Uvicorn with `--host 0.0.0.0`.
   An n8n cloud instance needs a reachable API URL; its localhost is a different machine.
4. Open **Receive question** and click **Listen for test event**.
5. Copy the Test URL shown in that node. In a second PowerShell terminal run:

```powershell
$body = @{ question = "What email address can I use to contact Zaio?" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://localhost:5678/webhook-test/zaio-question" -ContentType "application/json" -Body $body
```

Replace the example URL with the actual Test URL if your n8n uses another host.
The test listener usually accepts a single run; start it again for another test.
For repeated runs, publish/activate the workflow and use the Production URL
(`/webhook/zaio-question`). Keep this school demo on your computer.

`Receive question` uses the response-node mode. `Ask RAG API` sends
`{"question": $json.body.question}`. It retains the HTTP status and response body.
`Return answer` sends that body back, including an API 422 or 503 error when one
occurs. Connection failures return a JSON message with status 503. The HTTP timeout
is 1,800,000 ms (30 minutes), allowing a slow local CPU to finish a cold model request.
This increases the waiting limit, not inference speed. In an already imported
workflow, open Editor > Ask RAG API > Parameters > Options > Timeout, set
1800000, then publish the updated workflow. Changing the JSON file alone does
not update an existing n8n copy.

Send one supported question at a time. A timed-out client can leave the Python
inference running; repeatedly resending can queue more work. Before a clean retry,
stop and restart only the Python API to clear any old requests, leaving n8n running.
First send an unsupported question to confirm the connection without invoking
the chat model, then send the supported question once and allow it to finish.

Try a handbook question, a website question, an unsupported question and an empty
question. Save the execution output and show the canvas in your Loom recording.
Do not claim a working connection just because importing the JSON succeeded.
