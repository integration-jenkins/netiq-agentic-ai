# NETIQ AI Chatbot: Server Prerequisites

This page lists everything the server needs **before** the chatbot code is copied to it, so the code
starts without errors. It also explains how to replace the code later without losing users' chats.

## 1. What runs on the server

| Part | What it does | Port | Who reaches it |
|---|---|---|---|
| Chatbot backend | Answers questions, talks to NETIQ and to the AI models | 8000 | Only the chat screen on the same server |
| Chat screen (Streamlit) | The page users chat in | 8501 | Users' browsers |
| Ollama | Runs the AI models on the server itself | 11434 | Only this server |

The server must also be able to reach the **NETIQ APIs** (the NETIQ Java application).

The chat screen must open on the **same host name as NETIQ** (only the port differs). It finds out who
the user is from their NETIQ login in the same browser, and the browser only shares that login with the
same host name.

## 2. Install these once, before the code arrives

### Python
- **Python 3.13**. The chatbot was tested on 3.13.14; other versions have not been tested.
- The server needs internet access to the Python package site (PyPI), **or** we prepare an offline
  package bundle for it. Tell us which, and the server's operating system (Linux or Windows).
- The package install takes about 10 minutes.

### Ollama and the AI models
Install Ollama and keep it running, then download the models:

```
ollama pull qwen3:4b-instruct-2507-q4_K_M     # 2.5 GB, required: answers questions
ollama pull qwen3-embedding:0.6b              # 639 MB, required: document search
ollama pull qwen2.5-coder:7b                  # 4.7 GB, optional: SQL agent, switched off for now
```

If the server has no internet, the models can be copied from a machine that already has them.

### Machine size
- **Memory:** the models need about 5 GB on their own. **16 GB RAM** is the safe minimum.
- **Processor:** production has no graphics card, so everything runs on the processor. More cores
  give faster answers.
- **Disk:** about 4 GB for the required models (9 GB with the optional one), about 1 GB for the
  Python packages, plus room for logs (see section 7).

### Reranker model files (we hand these over)
These two files are not in the code repository (GitHub does not keep large model files). We send
them separately. Put them here, inside the chatbot folder:

```
data/models/ms-marco-MiniLM-L-6-v2/onnx/model.onnx      (87 MB)
data/models/ms-marco-MiniLM-L-6-v2/tokenizer.json       (0.7 MB)
```

If they are missing the chatbot still works, but document answers get worse: the right passage comes
first for about 54 of 100 questions instead of 63.

## 3. Blockers to clear before going live

| # | Blocker | What happens if it is not done | Who |
|---|---|---|---|
| 1 | **Each NETIQ report must be checked against the server's own NETIQ.** The chatbot only calls a report for real (LIVE mode) when it is marked as checked. The check script (step 5 of section 4) does this. On the laptop's NETIQ, 18 of 52 reports passed, 27 had no data to check and 7 failed; the server's data decides there. | A report that is not checked answers "not enabled for live data yet". With no report checked, LIVE mode answers no report question. | AI team |
| 2 | **NETIQ's report APIs are open without login** (`/api/**`). The chatbot needs no token, and it checks each user's circles itself before every call. But NETIQ treats any caller without a login as allowed to see all circles, and one API that starts a job (`/api/nodes/mw-tr-link/trigger-scheduler`) is open too. The chatbot never calls it: it is not on the allowed list. | Not a blocker for the chatbot, but anyone on the network can read all NETIQ data through these APIs. If login is turned on for `/api/**`, the chatbot must log in and keep NETIQ's login session, which is a small change on our side. | Java developer |
| 3 | **The NETIQ server must run the build that returns the user's circles** from `/auth/me` (the `circleList` field). | Users' circles are unknown, so every user is treated as allowed to see all circles. | Java developer / DevOps |
| 4 | **The `.env` file is stored in GitHub** with laptop settings. | Replacing the code overwrites the server's own settings. Remove it from GitHub (keep `.env.example`), or never copy it to the server. | Khushi |
| 5 | **A stray `netiq-ai/netiq-ai/data/` folder is stored in GitHub.** It holds an old search index and a chat history file. | Old data and someone's chats are copied to the server. Remove it from GitHub. | Khushi |

## 4. First-time install

Run these from the chatbot folder (`netiq-ai`). Always start the chatbot from this folder: it reads its
settings file `.env` from the folder it is started in.

1. **Create the Python environment and install the packages** at exactly the tested versions:

   ```
   python -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt -c constraints.txt
   ```

   On Windows use `.venv\Scripts\python.exe` instead of `.venv/bin/python` in every command.

2. **Create the settings file:** copy `.env.example` to `.env` and fill in the values from section 5.

3. **Copy the reranker model files** to the place shown in section 2.

4. **Build the document search index** (about 2 minutes, Ollama must be running):

   ```
   .venv/bin/python -m scripts.ingest_knowledge --force
   ```

5. **Check NETIQ's report APIs** (LIVE mode only; NETIQ must be running). Each report is called once for
   1 row, read only, and the reports that work are marked for LIVE mode:

   ```
   .venv/bin/python -m scripts.verify_live_apis --write
   ```

   It uses `NETIQ_API_BASE_URL` from `.env` (or add `--base-url http://netiq-host:6061`). It prints a table of
   PASS, NO_DATA and FAIL and saves it in `logs/verify_live_apis.json`. For each report that passes it also
   says whether NETIQ applies the vendor filter ("vendor filter works" or "IGNORED"); the chatbot only
   offers vendor answers where it works. Run it again after a NETIQ update.

6. **Start the backend:**

   ```
   .venv/bin/python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
   ```

7. **Start the chat screen** in a second window. Its settings (section 5, second table) must be set in
   this window first, because the chat screen does not read `.env`:

   ```
   .venv/bin/python -m streamlit run ui/streamlit/app.py --server.address 0.0.0.0 --server.port 8501
   ```

   `--server.address 0.0.0.0` is needed so users' browsers can reach it. Without it the chat screen
   only accepts connections from the server itself.

## 5. Settings to set on the server

Every setting, with its default, is listed in `.env.example`. These are the ones the server must set.

**In `.env` (read by the backend):**

| Setting | Server value | Why |
|---|---|---|
| `APP_ENV` | `production` | Also switches on the token check for the chatbot's own API. |
| `NETIQ_API_MODE` | `LIVE`, after step 5 of section 4 | MOCK shows sample data only. |
| `NETIQ_API_BASE_URL` | Address of the NETIQ server, e.g. `http://netiq-host:6061` | Where NETIQ runs. |
| `NETIQ_API_AUTH_TOKEN` | Leave empty | NETIQ's report APIs need no login today (blocker 2). Set it only if the Java team adds token login. Keep secret. |
| `NETIQ_APP_AUTH_TOKEN` | A long random value | Callers of the chatbot's API must send it. **Must not contain the word "admin"**: any token containing it is treated as an administrator. |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Where Ollama runs. Wins over `ollama_base_url` in `configs/models.yaml`. |
| `SESSION_IDLE_TIMEOUT` | `1800` | A chat login ends after 30 minutes without activity, the same as NETIQ. |
| `LOG_DIR` | A folder **outside** the chatbot folder, e.g. `/var/netiq-ai/logs` | Keeps logs when the code is replaced. |
| `CHAT_DB_PATH` | A file **outside** the chatbot folder, e.g. `/var/netiq-ai/chat_history.db` | Keeps users' chats when the code is replaced. |
| `LLM_MAX_CONCURRENCY` | `1` (the default; leave it out) | Questions take turns with the AI model and wait in the chatbot, where waiting is not timed. With several at once, questions waiting inside Ollama ran out of time and users saw "AI model is not responding". |

**In the chat screen's window (set before starting Streamlit):**

| Setting | Server value | Why |
|---|---|---|
| `NETIQ_AI_BASE_URL` | `http://127.0.0.1:8000` | Where the backend runs. |
| `NETIQ_AI_API_KEY` | The same value as `NETIQ_APP_AUTH_TOKEN` | With `APP_ENV=production` the backend rejects the chat screen without it. |
| `NETIQ_WEB_URL` | NETIQ login page address, e.g. `http://netiq-host:6061` | The link users get when they are not logged in. Leave empty if NETIQ is on the same host at port 6061. |
| `NETIQ_AI_REQUEST_TIMEOUT` | `300` (the default; leave it out) | Seconds the screen waits for an answer. On a server without a graphics card one answer takes about 35 seconds, and questions take turns. |

## 6. Replacing the code later

These are **not** part of the code. Keep them when the code folder is replaced, or users lose their
chats and the chatbot loses its setup:

| Keep | What it is |
|---|---|
| `.env` | The server's settings |
| Chat history file (`CHAT_DB_PATH`) | All users' chats |
| Logs folder (`LOG_DIR`) | All logs |
| `data/chromadb/` | The document search index (can be rebuilt with step 4 of section 4) |
| `data/models/` | The reranker model files |

If `LOG_DIR` and `CHAT_DB_PATH` point outside the chatbot folder (section 5), only `.env`,
`data/chromadb/` and `data/models/` need to be kept.

Steps for an update:
1. Stop the chat screen and the backend.
2. Back up the items in the table above.
3. Replace the code, then put the kept items back.
4. Install packages again (step 1 of section 4); it is quick when nothing changed.
5. Rebuild the search index (step 4 of section 4) only if the knowledge files in `data/knowledge` changed.
6. Run the report check again (step 5 of section 4). The marks it writes are part of the code, so new code brings the laptop's marks.
7. Start the backend and the chat screen, then run the checks below.

## 7. Checks after starting

1. Open `http://<server>:8000/health`. It should show `"status": "ok"` and the mode (MOCK or LIVE).
   `http://<server>:8000/health?details=true` also shows whether Ollama and the models are found.
2. Open the chat screen at `http://<server>:8501` in a browser where you are logged in to NETIQ, and ask
   "How to find RAN report in UI". You should get a step-by-step answer.
3. In LIVE mode, ask "Retrieve MW node inventory for Bihar". You should get a table whose total matches
   NETIQ's own report screen for that circle.
4. Check that new files appear in the logs folder, and that `errors.log` has no `reranker_failed` line
   after a question. If it has, the reranker model folder is missing (section 2) and answers are less
   precise; the line's `reason` names the missing file.

Things to know:
- **Logs are never deleted automatically** (a team decision). Plan disk space, or have operations
  archive old log files.
- The first question after a start can take a few extra seconds while the models load.
