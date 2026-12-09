# NetIQ Agentic AI

Starter project structure for the NetIQ Agentic AI chatbot.

## Top-level layout

- `app/`: Agent implementations, orchestration workflow and LLM application logic.
- `src/`: API, settings, schemas, observability, sessions, tools, adapters and security.
- `configs/`: Version-controlled YAML policies and report metadata.
- `knowledge_base/`: Telecom glossary, business rules, report documentation and SOPs.
- `data/`: Knowledge assets, indexes, snapshots and fixtures.
- `integration/`: Java gateway, React panel and generated OpenAPI contract.
- `tests/`: Unit, workflow, end-to-end, security, failure and benchmark tests.

## Architectural boundaries

1. `src/adapters/` is the only external-I/O boundary.
2. `src/tools/data_extraction/` performs deterministic operations and must not call an LLM.
3. `src/schemas/` contains shared contracts; keep dependencies minimal and stable.
4. `configs/allowed_apis.yaml` defines the exact approved HTTP method/path allow-list. The NETIQ HTTP adapter must enforce it.
5. Keep secrets out of version-controlled YAML; use environment variables or an approved secret provider.

This archive is a scaffold: implementation files are placeholders, not working application logic.

---
## Python service setup update - FastAPI skeleton, config, health endpoint.
What I added or changed

- `app/main.py`: creates the app. Start it with uvicorn app.main:app --reload --port 8000.
- `src/api/app.py`: builds the app, includes the routers, and serves /.
- `src/api/routes/`: health.py, chat.py, reports.py, metadata.py and export.py, each a few lines.
- `ui/web/`: an empty folder for the UI. If it contains an index.html, / serves it. Otherwise / shows a one-line - placeholder.
- `requirements.txt`: now lists the dependencies.
- `tests/unit/test_api_smoke.py`: one small test file that checks the routes are wired.

What each route does today

- `GET /` serves the UI placeholder.
- `GET /` health returns {"status": "ok", "mode": "MOCK"}.
- `POST /v1/chat` returns a placeholder answer, using your existing ChatRequest and ChatResponse.
- `GET /v1/metadata/reports` and `/v1/metadata/reports/{id}`, `POST /v1/reports/query` and `POST /v1/export` return 501. 
Each has a TODO naming the existing code to wire it to.

## NETIQ Login Integration

- Added `src/security/netiq_login.py` to call the NETIQ login API, store each session's user JSON, and expose login/session routes.
- Updated `src/settings/env.py` with the NETIQ backend defaults: `NETIQ_API_BASE_URL=http://localhost:6061`, `NETIQ_LOGIN_PATH=/api/login`, and `NETIQ_LOGIN_METHOD=GET`.
- Updated `app/main.py` to add the project root to Python's import path before creating the app. Start the service with `uvicorn app.main:app --reload --port 8000`.
- Updated `src/api/app.py` to register the NETIQ authentication router with the application.

## Session Management

Each logged-in NETIQ user now has their own saved chats, and a follow-up question carries the earlier part of the chat with it.

What it does

- Login session: uses the NETIQ login from `src/security/netiq_login.py`, so there is no second login. A session ends after 30 minutes without activity (`SESSION_IDLE_TIMEOUT=1800` in `.env`). After that the chat routes answer 401. The chats stay saved and open again after the next login.
- My chats: every chat belongs to one user. Another user cannot open it or write to it.
- Short-term memory (inside one chat): a question that stands on its own is sent with no history. A follow-up ("and 5G?", "aur iska vendor?", "show the same for MH") is sent with the last two questions and answers, kept short. Failed or placeholder answers are never sent as history.
- How a follow-up is spotted: for now by simple rules, not by the AI model. A message counts as a follow-up if it is 2 words or fewer, starts with words like and / also / what about / aur / phir, points back with words like it / same / previous / iska / wahi, says "this / that" + report, site, circle..., or replies to a question the assistant asked. Spotting follow-ups with the AI model will come later in the Entity Extraction and Intent Detection task.
- Long-term memory (across chats): counts which circles each user asks about, from the circle box and from the question text. A circle named in both places counts once.
- Chat summaries: when the user leaves a chat, a local model writes a one-line summary of the questions in the background (`chat_summarizer` in `configs/models.yaml`, Qwen3 4B). If Ollama is not running, the chat simply has no summary yet and everything else still works.
- Storage: one SQLite file, `data/session/chat_history.db` (change it with `CHAT_DB_PATH`). Chats not used for 30 days are deleted. Circle counts and summaries are deleted after 90 days.
- Answers: come from the orchestrator and are saved whole, table included (see "Session Management in the Streamlit UI" below).

Routes (all need the NETIQ login session cookie or the `X-Session-ID` header)

- `GET /v1/conversations`: my chats, with their summaries.
- `POST /v1/conversations`: start a new chat.
- `GET /v1/conversations/{conversation_id}`: open a chat with all its messages.
- `POST /v1/conversations/{conversation_id}/messages`: ask a question. The reply also shows whether history was sent and which circles were counted.

Files added

- `src/session/chat_store.py`: saves chats, messages, circle counts and summaries.
- `src/session/history_policy.py`: decides if a question is a follow-up and how much history goes with it.
- `src/session/identity.py`: reads the logged-in user from the NETIQ session and finds circle names in a question.
- `src/session/chat_summary.py`: writes the one-line chat summaries.
- `src/api/routes/conversations.py`: the chat routes above.
- New entries in `configs/api_routes.yaml` (routes), `configs/models.yaml` (`chat_summarizer` role) and `.env.example` (session settings).
- Tests: `tests/unit/test_session_memory.py` and `tests/workflow/test_conversation_api.py`.

How to try it: in the Streamlit UI, see "Session Management in the Streamlit UI" below. For chat summaries, start Ollama with `qwen3:4b-instruct-2507` pulled.

Run the tests: `python -m pytest tests/unit/test_session_memory.py tests/workflow/test_conversation_api.py`

## Session Management in the Streamlit UI

Session management now works in the Streamlit UI (`ui/streamlit`), the same way it worked on the old demo page, which is now removed. Answers come from the orchestrator, so a saved chat keeps the real answers with their tables.

What it does

- No login form: the chat opens for the user who is already logged in to NETIQ in the same browser. NETIQ keeps its login in a browser cookie, and the backend asks NETIQ (`GET /auth/me`) who owns it. No username or password is asked.
- Same host name: browsers share cookies by host name, not port, so open NETIQ and the chatbot with the same host name. `localhost` and `127.0.0.1` count as different.
- Not logged in to NETIQ: the page says "Log in to NETIQ first" with a link. Log in to NETIQ, then reload the chatbot page. Streamlit reads the cookies only when the page opens.
- Sidebar: who is logged in and their circles, New Conversation, and My chats: the user's saved chats, newest first, with the one-line summary and the time. Click a chat to open it again. There is no Log out button; logging out happens in NETIQ.
- New chat: it is saved when its first question is sent.
- Answers: the backend works out the follow-up history, counts the circles, asks the orchestrator for the answer, and saves the question and the whole answer (text, number cards, table rows, sources, export). The answer is the same one `/v1/chat` gives. A reopened chat shows its tables again.
- Follow-up tag: under each answer, "Follow-up, so chat history was sent" or "New question, no history sent". For the newest answer, "What the AI received as history with this question" shows the history text.
- Filters: the circle, domain and report picked in the sidebar go with the question. The circle also counts for long-term memory.
- A failed answer: the question and a short "Sorry, I couldn't answer..." reply are saved, and the error shows with a Retry button. Such replies are never sent as history.
- Session end: the chatbot session ends after 30 minutes without activity. If the user is still logged in to NETIQ, it is renewed quietly: the open chat stays, and a question that was not sent can be sent with Retry. If not, the page asks to log in to NETIQ. The chats stay saved.
- Logging out of NETIQ: the open chatbot page keeps working until it is reloaded or stays unused for 30 minutes.
- Table pages and Excel export: these work for the logged-in user. The page and export routes now also accept the NETIQ login, and an ended login gets 401. Without a login they work as before, with the API key.
- For now: the orchestrator does not use the history text yet. It keeps its own memory for each chat (last report, circle and result). The history is worked out and shown, ready for when the orchestrator uses it.
- Older tables: page buttons and export work for 1 hour after the answer, because results are kept in memory for 1 hour. After that the saved first page still shows.
- Logging: the `chat_question` line in `api.log` now also shows the route the orchestrator chose (`intent`, `agent`, `status`).

Files added or changed

- `ui/streamlit/components/login_panel.py` (new): takes the user from the NETIQ login cookie, or shows "Log in to NETIQ first".
- `ui/streamlit/app.py`: opens the chat only for a user logged in to NETIQ.
- `ui/streamlit/components/sidebar.py`: the user and My chats.
- `ui/streamlit/components/chat_panel.py`: sends each question to the saved chat and shows the follow-up tag and the history.
- `ui/streamlit/session_manager.py`: keeps the session and the open chat, and opens a saved chat.
- `ui/streamlit/api_client.py`: sends the session as the `X-Session-ID` header, and has new calls for the session and chats.
- `ui/streamlit/config.py`: `NETIQ_WEB_URL`, the NETIQ link on the "Log in to NETIQ first" message. When empty, it is this host on port 6061.
- `src/api/routes/conversations.py`: new route `POST /v1/session/netiq`, which starts a session from the NETIQ login cookie. The message route gets the answer from the orchestrator and saves it whole. The demo page route is removed.
- `src/session/identity.py`: asks NETIQ who owns the cookie (path set by `NETIQ_USERINFO_PATH`, default `/auth/me`), and lets the table page and export routes read the session.
- `src/api/routes/reports.py` and `src/api/routes/export.py`: accept the NETIQ login.
- `src/api/middleware.py`: `POST /v1/session/netiq` is written to `audit.log` as a login.
- `configs/api_routes.yaml`: `/v1/session/netiq` added, `/chat-demo` removed.
- Removed: `ui/web/chat_demo.html` (the old demo page) and its route `GET /chat-demo`.
- Tests: `tests/workflow/test_conversation_api.py` and `tests/unit/test_streamlit_ui.py`.

How to try it

1. Start the NETIQ backend on port 6061 (needed for login).
2. From this folder, start the service: `python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000`.
3. Start the UI: `python -m streamlit run ui/streamlit/app.py --server.address 127.0.0.1 --server.port 8501`.
4. Log in to NETIQ at http://127.0.0.1:6061, then open http://127.0.0.1:8501 in the same browser. Use the same host name for both.
5. Ask "How many 4G cells are available in Bihar?", then "and 5G?". The second answer says "Follow-up, so chat history was sent".
6. Click New Conversation, then click the first chat under My chats. It opens again with its table.

Run the tests: `python -m pytest tests/workflow/test_conversation_api.py tests/unit/test_streamlit_ui.py`

## Logging and Monitoring

Every request now leaves a trail in the `logs/` folder. Each line shows which request it belongs to, so one answer can be followed from the question through every LLM call and NETIQ API call. This uses Python's built-in `logging`, so there are no new packages.

What it does

- Request ID: every request gets an ID, and it appears on every log line that request writes, in every file. If the caller sends an `X-Correlation-ID` header, that ID is used. Otherwise a new one is made. A header value with odd characters or more than 64 characters is replaced with a new ID. The ID is sent back in the `X-Correlation-ID` response header and passed on in the same header to NETIQ API calls.
- One line per request in `api.log`: method, route, status, time taken in ms, and the user name once logged in.
- One line per LLM call in `llm.log`: model, role, time taken, tokens in and out, and tokens per second. A failed call is logged with the error and then raised as before.
- One line per NETIQ API call in `tools.log`: report, mode, circle, rows returned, and time taken, or the error.
- Audit trail in `audit.log`: successful and failed logins, logouts, and requests refused with 401 or 403.
- Errors: every warning and error is also copied to `errors.log`. A crash is written with its full stack trace. The user gets a short 500 reply that includes the request ID, so a complaint can be traced.
- Never logged: passwords, tokens, cookies, session IDs and API keys. They are replaced with `[REDACTED]` wherever they appear, even inside a URL or an error message. The question text is not logged either, only its length. Library lines that print full URLs are switched off, because the NETIQ login can send the password in the URL.
- Format: each line in a file is one JSON object with the same core fields: `timestamp`, `level`, `module`, `event`, `request_id`, plus that event's own fields. The console shows a short, readable version.
- Old files: at midnight each file starts fresh. The old one is kept with the date added to its name. Old files are never deleted automatically; clearing them is a manual decision.

Log files

| File | What goes in it |
|---|---|
| `api.log` | one line per request |
| `llm.log` | every LLM call |
| `tools.log` | NETIQ API calls and report tools |
| `agents.log` | orchestrator and agents (empty until they are built) |
| `database.log` | chat database failures and clean-ups |
| `audit.log` | logins, logouts, refused requests |
| `errors.log` | a copy of every warning and error |
| `app.log` | everything else, including server start and stop |

A file is created only when its first line is written, so not all of them show up at once.

Example line from `api.log`:

```json
{"timestamp": "2026-11-26T11:57:34.523+05:30", "level": "INFO", "module": "src.api.middleware", "event": "request_done", "request_id": "e2e-health", "method": "GET", "route": "/health", "status": 200, "duration_ms": 1.9, "user": null}
```

Settings (in `.env` or as environment variables)

- `LOG_LEVEL`: `DEBUG`, `INFO` (default), `WARNING` or `ERROR`.
- `LOG_DIR`: where the files go. The default is `logs/` inside this folder. The `logs/` folder is not committed to git.
- Everything else (files, which code writes to which file, keeping old files) is in `configs/logging.yaml`.

Monitoring

`python -m src.observability.metrics` prints today's numbers from the log files: requests, server errors, refused requests, average and slowest response times, LLM calls and failures, average LLM time and tokens, calls per model, and NETIQ API calls and failures. Add a date for another day: `python -m src.observability.metrics 2026-11-25`. Alerts and health checks on the server are a separate, later task.

Files added or changed

- `configs/logging.yaml` (new): the one place for all logging settings.
- `src/observability/logging.py`: the JSON line format, the hiding of secrets, and the setup.
- `src/observability/correlation.py`: holds the current request's ID and user.
- `src/observability/audit.py`: the audit logger.
- `src/observability/metrics.py`: the monitoring summary.
- `src/api/middleware.py`: gives each request its ID, writes its line in `api.log` and the audit lines, and catches crashes.
- `src/api/app.py`: two lines that turn logging on and add the middleware.
- `src/adapters/llm/provider.py`: the `llm.log` line for each LLM call.
- `src/adapters/netiq_http/client.py`: the `tools.log` line for each NETIQ API call.
- `src/session/chat_store.py`, `src/session/identity.py` and `src/api/routes/conversations.py`: chat database failures and clean-ups, the user name on the request line, and one line per chat question.
- `.gitignore` (new): keeps `logs/` out of git.
- Tests: `tests/unit/test_logging.py`.

How to try it

1. From this folder, start the service: `python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000`.
2. Send a request with your own ID: `curl.exe -H "X-Correlation-ID: my-test-1" http://127.0.0.1:8000/health`.
3. Open `logs/api.log`. The last line has `"request_id": "my-test-1"`.
4. See the day's numbers: `python -m src.observability.metrics`.

Run the tests: `python -m pytest tests/unit/test_logging.py`


## Embedding-Grounded Knowledge Answers

Factual knowledge answers use hybrid keyword and vector retrieval over the two approved Markdown knowledge documents, followed by relevance checks and a grounded answer prompt. The chatbot does not load fixed-Q&A JSON or substitute saved answers. Questions that match a registered report continue through the report route; other knowledge questions are answered from retrieved evidence, or return an insufficient-evidence response.

`netiq_chatbot_knowledge_base.json` is retained only as gold metadata for `scripts/eval_retrieval.py`; it is not loaded by the chatbot. The fixed-answer exports `netiq_fixed_qa.json` and `netiq_fixed_qa_expanded.json` are not part of the runtime.

See [docs/knowledge_ingestion.md](docs/knowledge_ingestion.md) for indexing, model setup, and retrieval troubleshooting.

## Document Processing, Embedding & Vector Knowledge Base (Offline RAG)

The chatbot now supports document processing and embedding generation using only the two approved NETIQ documents stored in `data/knowledge/`:

- `NETIQ_Solution_Document_v3.3_04-10-2026.pdf`
- `NETIQ_User_Manual_Avendum_v3.5_04-10-2026.pdf`

No other documents are included in the document embedding pipeline.

### What it does

- **Document loading:** Reads the two approved PDF documents from `data/knowledge/`.
- **Text extraction:** Extracts document text page by page using PyMuPDF.
- **Document chunking:** Splits extracted text into manageable overlapping chunks (1100 characters with 180 characters overlap).
- **Metadata generation:** Each chunk stores its source document, document title, page number, chunk number and document type.
- **Offline embeddings:** Uses the locally hosted Ollama embedding model configured in `configs/models.yaml`. The configured embedding model is `qwen3-embedding:0.6b`.
- **Vector storage:** Generates embeddings and stores them in a persistent ChromaDB collection.
- **Knowledge retrieval:** The chatbot embeds incoming questions, searches the stored vectors and retrieves the most relevant document chunks.
- **Grounded answers:** Retrieved document content can be used by the Knowledge Agent to generate answers based on the NETIQ Solution Document and User Manual, with source metadata available for citations.

### Document Processing Architecture

1. Load approved PDF documents from `data/knowledge/`.
2. Extract and clean text page by page.
3. Split text into overlapping chunks.
4. Attach document and page-level metadata.
5. Generate embeddings using the configured local Ollama embedding model.
6. Store vectors and metadata in ChromaDB.
7. Retrieve relevant chunks when the chatbot receives a knowledge-related question.
8. Pass retrieved context to the Knowledge Agent for answer generation.

### Configuration

The embedding model and vector database settings are maintained in `configs/models.yaml`.

| Configuration | Value |
|---|---|
| Embedding provider | Ollama (local) |
| Embedding model | `qwen3-embedding:0.6b` |
| Source directory | `data/knowledge/` |
| Vector database | ChromaDB |
| Persistent storage | `data/chromadb/` |
| Collection | `netiq_official_manuals` |
| Chunk size | 1100 characters |
| Chunk overlap | 180 characters |
| Retrieval top-k | 5 |
| Maximum cosine distance | 0.8 |

The embedding model is selected through configuration rather than hardcoded into the document processing implementation. Automatic model downloading is disabled.


### Vector Metadata

Every stored chunk includes metadata such as:

- `source_file`
- `document_title`
- `page`
- `chunk`
- `doc_type`
- `source_path`

This allows the chatbot to identify the original document and page associated with retrieved information.

### Files Added or Changed

| File | Purpose |
|---|---|
| `app/knowledge/vector_store.py` | Document extraction, chunking, embedding generation, ChromaDB storage and retrieval |
| `app/knowledge/__init__.py` | Knowledge package initialization |
| `scripts/ingest_knowledge.py` | Document ingestion and embedding generation entry point |
| `configs/models.yaml` | Embedding model and knowledge indexing configuration |
| `app/orchestrator/chat_service.py` | Knowledge retrieval integration into chat orchestration |
| `src/api/routes/agents.py` | Knowledge agent retrieval integration |
| `data/knowledge/` | Approved NETIQ Solution Document and User Manual |
| `docs/knowledge_ingestion.md` | Document ingestion and execution guide |
| `tests/unit/test_knowledge_chunking.py` | Document chunking tests |
| `requirements.txt` | ChromaDB and PyMuPDF dependencies |

### How to Run

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Ensure Ollama is running and the configured embedding model is available locally:

```bash
ollama list
```

Generate document embeddings and populate ChromaDB:

```bash
python -m scripts.ingest_knowledge
```

Rebuild the vector index:

```bash
python -m scripts.ingest_knowledge --force
```

Start the FastAPI service:

```bash
python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```

### Storage

- Original documents: `data/knowledge/`
- Persistent vector database: `data/chromadb/`
- Ingestion documentation: `docs/knowledge_ingestion.md`

Once document ingestion is completed, the generated vectors remain persistently stored in ChromaDB. The chatbot can reuse these embeddings for subsequent questions without reprocessing the original PDFs on every request.

### Validation

- Document chunking unit tests added.
- Python compilation checked.
- YAML configuration validated.
- Actual Ollama embedding generation and ChromaDB end-to-end retrieval require execution in the local environment.

**Scope restriction:** The document embedding pipeline is limited to the NETIQ Solution Document v3.3 and NETIQ User Manual v3.5. Other knowledge files and fixed Q&A resources are not included in this PDF embedding pipeline.


## Hybrid Search and Source References

Knowledge questions can now be searched in two ways at once: by exact words (keyword search) and by meaning (vector search). The two result lists are merged into one, re-ordered by a small reranking model, checked for relevance, and every passage comes back with its document, section and page. It works on the chunks stored in ChromaDB and uses the same embedding model. Nothing new has to be installed: the two extra packages it uses (`onnxruntime`, `tokenizers`) already come with ChromaDB and are now also listed in `requirements.txt`.

The chat now uses this search for knowledge questions (it replaces the vector-only search described above). The order is: an approved fixed Q&A answer first, when the question matches one confidently; otherwise this search. The knowledge agent receives one passage per document section and page. Users cannot open the source documents, so the answer text never names a document, section or page: the LLM is told not to, any leftover tag such as `[NETIQ User Manual … §1.2.1 p.8]` is removed, pointers copied from the documents such as "defined in Section 19" are cut out, and a sentence that only points into a document ("Section 22 (Appendix) lists …") is dropped. If nothing but such pointers was left, the answer is "INSUFFICIENT_EVIDENCE". The sources (document, section, page) are still returned with the answer and shown in the "Data Sources & Evidence" panel. If nothing passes the relevance check, the chat answers "INSUFFICIENT_EVIDENCE" without calling the LLM. If the search itself fails, the user gets a plain "document search is unavailable" message; the technical details go only to the log.

How it works

1. The question is checked: an empty question is not searched.
2. If the question names one document ("user manual" or "solution document"), both searches look only in that document.
3. Keyword search (BM25) and vector search run at the same time. Keyword search uses the same chunks and chunk IDs as ChromaDB, so both lists talk about the same chunks. Codes such as SOP-RAN-402, 9.10.6 or 4G are kept as one word.
4. The two lists are merged by rank (Reciprocal Rank Fusion), so a chunk found by both searches comes first. Repeated text is dropped.
5. A reranking model (ms-marco-MiniLM-L-6-v2, run on the CPU) reads the question together with each candidate passage and puts the best answers first. If its files are missing or it fails, the merged order is kept.
6. The relevance check looks at how close each passage is to the question. The result is one of:
   - `FOUND`: the passages that pass go on, best first, at most 5.
   - `NOT_FOUND`: nothing passed, so the LLM should not be asked to guess.
   - `RETRIEVAL_ERROR`: the search itself failed (for example, the index is missing). This is never reported as `NOT_FOUND`.
7. Each passage gets its source from the stored metadata: document name, section number, section title, file and page. A passage without a file or page is dropped, never guessed.

If Ollama is down, keyword search carries on alone and the result is marked `bm25_only`. Both fallbacks can be switched off in the settings.

Changes to document processing

- Each chunk now records the section it belongs to (number and title), taken from the PDF's own bookmarks. A chunk never mixes two sections.
- The page header and footer lines (document name, "Confidential", page number) are removed before chunking. They were inside about half of all chunks.
- The contents, document-control and revision-history pages are skipped.
- Tables come from the Word copy of each PDF (the `.docx` with the same name in `data/knowledge/`). Word keeps every row and column, so each table is stored as clean `cell | cell` rows with its header repeated, under the same section and page as in the PDF, and marked as a table. PDF text runs table cells together, so the clean version helps the search and the LLM. If the Word copy is missing, tables are only in the PDF text (ingestion prints a warning).
- After this change the index must be rebuilt once: `python -m scripts.ingest_knowledge --force` (1015 chunks, 242 of them tables).

Results on 1 Dec 2026 (721 approved questions and their rephrasings; a hit is the right document and a page inside the expected section)

| Search | Right passage first | Right passage in top 5 |
|---|---|---|
| Keyword only | 51.0% | 76.6% |
| Vector only | 40.1% | 63.8% |
| Hybrid | 54.1% | 79.1% |
| Hybrid + reranker (what the chat gets) | **63.5%** | **84.3%** |

- The section-based, cleaned chunks raised every row by 3 to 7 points compared with the first run on 30 Nov. Adding the clean tables left these numbers about the same (top 5 is 1 point lower, because a table and its PDF text can take two of the five places); their gain is in the answer, since the LLM now reads real rows and columns.
- The vector search gets a short task instruction in front of the question (Qwen3 recommends this). Without it, vector search found the right passage first only 18.7% of the time.
- Time per question on the dev laptop: about 0.7 seconds in the middle case (0.38 s for the embedding, 0.34 s for the reranker). The slowest 1 in 20 questions take up to 5.5 seconds; this still needs work.
- When the server starts, a background step loads the index, the keyword index, the reranker and the LLM (`warm_up_on_start` in `configs/knowledge.yaml`). The server is ready at once; about 7 seconds later the warm-up is done. The first knowledge question then took about 5 seconds instead of about 14.
- A larger reranker (bge-reranker-base) was tried and stopped: on the CPU it needed more than 7 seconds per question.
- Relevance cutoff: 0.42 (it was 0.8, which let every unrelated question through). Tested on 721 real questions and 57 questions the documents cannot answer: 95.6% of real questions get an answer, and 48 of the 57 unanswerable ones are correctly told "not found". The ones that still pass are short general questions such as "weather today"; the chat's question router and the knowledge agent's own "insufficient evidence" reply are there to catch those. About 5% of real questions will get "not found" by mistake.

Reranker model files (one-time, copied in advance because the server has no internet)

The model is about 90 MB and is not committed. Download it once on a machine with internet, then copy the folder to the same place on the server:

```bash
python -c "from huggingface_hub import hf_hub_download as d; [d('cross-encoder/ms-marco-MiniLM-L-6-v2', f, local_dir='data/models/ms-marco-MiniLM-L-6-v2') for f in ('onnx/model.onnx', 'tokenizer.json')]"
```

Settings: `configs/knowledge.yaml` holds how many results each search returns, the merge settings, the reranker switch and model paths, the relevance cutoff, the fallbacks and the document names. Its search lines go to `logs/tools.log` as `knowledge_search`, with the question's length but never its text.

Virtual environment

Use the project-local `venv` referenced by `venv\Scripts\activate.bat`. Create it if it does not exist, and always install and run packages through that same interpreter:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install pytest
```

Run `.\venv\Scripts\Activate.ps1` in every new PowerShell terminal before starting the backend, Streamlit or the tests. In VS Code, choose `venv\Scripts\python.exe` under "Python: Select Interpreter". To verify the active environment, run `python -m pip show chromadb`; do not rely on a package installed into a different Python environment.

Files added or changed

- `app/knowledge/retrieval/` (new): `bm25_search.py`, `vector_search.py`, `hybrid_search.py`, `rrf.py`, `metadata_filter.py`, `deduplication.py`, `reranker.py`, `retrieval_validation.py`, `source_references.py`, `retrieval_pipeline.py`, `schemas.py`.
- `app/knowledge/pdf_sections.py` (new): removes page headers and footers, skips the contents pages, and finds each chunk's section.
- `app/knowledge/docx_tables.py` (new): reads the tables from the Word copy and finds their section and page in the PDF.
- `app/knowledge/warm_up.py` (new) and `src/api/app.py`: the start-up warm-up described above.
- `app/llms/knowledge_agent.py`: the LLM is told not to mention document names, sections or pages in the answer.
- `app/orchestrator/chat_service.py`: `_load_knowledge_docs` now calls the hybrid search and builds the section citations, and document tags are removed from the answer text; the "index unavailable" reply no longer shows technical error text. The developer test agents in `src/api/routes/agents.py` use the same function, so they get the new search too.
- `app/knowledge/vector_store.py`: ingestion now uses the cleaned, section-based text and stores the section in each chunk. ChromaDB's anonymous usage statistics (telemetry) are switched off, so nothing tries to leave the machine. The store is now opened only once even when the start-up warm-up and the first question ask for it at the same moment (before, one of them could fail with "index unavailable").
- `data/knowledge/kb_unanswerable.jsonl` (new): 50 questions the documents cannot answer (off-topic, telecom questions outside NETIQ, Hinglish), used to tune the relevance cutoff. They are a first draft and should be reviewed by the team.
- `configs/knowledge.yaml`: the retrieval settings.
- `src/settings/loader.py`: reads `configs/knowledge.yaml`.
- `configs/logging.yaml`: sends the search lines to `tools.log`.
- `requirements.txt`: lists `onnxruntime` and `tokenizers`.
- `.gitignore`: keeps Python virtual environments, `data/chromadb/` and `data/models/` out of git.
- `scripts/eval_retrieval.py` (new): measures keyword, vector, hybrid and reranked search and the relevance cutoff.
- Tests: `tests/unit/test_hybrid_retrieval.py` (including the chat hand-off), `tests/unit/test_pdf_sections.py`, `tests/unit/test_docx_tables.py`, `tests/unit/test_knowledge_warm_up.py`, a telemetry check in `tests/unit/test_knowledge_chunking.py`, and the "index unavailable" chat reply in `tests/workflow/test_chat_and_export_api.py`.

Other changes in this commit

- Logging: old log files are no longer deleted after 30 days (90 for `audit.log`); they are kept until someone removes them (`configs/logging.yaml`, test in `tests/unit/test_logging.py`).
- The CPLANE/UPLANE chat test now expects the correct answer for a question the documents do not cover: "INSUFFICIENT_EVIDENCE", not an invented explanation (`tests/workflow/test_chat_and_export_api.py`).

How to try it (venv active, Ollama running, index rebuilt, reranker files downloaded)

```bash
python -m scripts.eval_retrieval --limit 100
python -m scripts.eval_retrieval --quick   # ranking comparison only, about 5 minutes for all questions
python -c "from app.knowledge.retrieval import retrieve; r = retrieve('How does NETIQ identify MW nodes?'); print(r.status, [(s.document_name, s.section, s.page) for s in r.sources])"
```

Run the tests: `python -m pytest tests/unit/test_hybrid_retrieval.py tests/unit/test_pdf_sections.py`


## Cleaner Knowledge Answers and Better Question Routing

Two fixes for how knowledge questions are answered in the chat.

No document references in answers

- Users cannot open the source documents, so a knowledge answer no longer names a document, section, appendix, figure or page.
- The LLM is told not to, and the chat also removes anything that slips through: tags such as `[User Manual §1.1.3 p.7]`, pointers such as "defined in Section 19", and sentences that only point into a document. If nothing else is left, the answer is "INSUFFICIENT_EVIDENCE".
- The sources are still listed in the "Data Sources & Evidence" panel.

More questions reach the document search

- A question about using the tool ("how to find RAN report in UI", "Where can I see the wireline VLAN report?") now goes to the document search even when it mentions a report. If it names a circle or a record ID ("how many 4G cells in Delhi?", "Where is site S-1001?"), it still goes to the reports.
- When no report matches, the question goes to the document search even without a question word ("System overview"). Unrelated questions still get "INSUFFICIENT_EVIDENCE" or the out-of-scope reply.
- Still open: knowledge questions that contain report words but no "how/where" wording ("Which microwave vendors are covered in the board report?") still go to the reports; the report selector needs its own fix.

Files changed: `app/llms/knowledge_agent.py`, `app/orchestrator/chat_service.py`, `tests/workflow/test_chat_and_export_api.py`.

## Fewer "Insufficient Evidence" Answers and Faster Replies

Three fixes for the knowledge chat, found by testing with questions taken straight from the two documents.

Long sections are now sent in full

- A long section of a document is stored in several pieces (chunks). The search found the first piece, because it names the topic, but the table or the later steps that hold the answer were in the next pieces and never reached the AI. So "List all eight AI Intelligence dashboards" and "Explain how NETIQ stitches a RAN service to the Core network" got "INSUFFICIENT_EVIDENCE".
- Now the two best pieces each bring the next two pieces of their own section, placed right after them.
- Checked on 128 test questions: correct answers went from 82 to 83 and wrong answers from 7 to 5; no correct answer got worse. It adds about 0.1 s per question.

Questions that assume NETIQ changes the network

- "Why does NETIQ push corrected PCI values to the network automatically?" assumes something NETIQ never does, so no passage was close enough and the chat said "No approved local knowledge documents matched".
- Now, when a question talks about pushing, writing back, auto-correcting or remediating, the "Out of Scope" section of the Solution Document is always sent. The answer then corrects the question: "NETIQ does not push corrected PCI values to the network automatically ... NETIQ is read-and-reconcile only."
- The word patterns match 3 of the 128 test questions (all of this kind) and none of the team's 431 knowledge and 698 orchestrator test questions.

Faster replies

- Windows 11 runs a program in "efficiency mode" (slow processor cores) when its terminal window is in the background, for example while someone uses the chat in the browser. The search then took 5 to 6 seconds instead of under 1 second. The API now switches this off for itself when it starts. This only happens on Windows; nothing changes on other systems.
- Ollama unloaded both AI models after 5 minutes without questions, so the next question waited for them to load again. They now stay loaded for 30 minutes.
- The chat screen shows the latency in seconds (for example "1.9 s").
- On the dev laptop the 8 test questions now take 1.1 to 2.3 seconds each; before, the chat often showed 5 to 9 seconds.

Settings

- `configs/knowledge.yaml`: `next_chunks` (2 pieces) and `next_chunks_for_top` (for the 2 best pieces); 0 switches this off. `pinned_sections`: the section that is always sent and the word patterns that trigger it.
- `configs/models.yaml`: `keep_alive` ("30m"), how long Ollama keeps the models loaded.

Still open

- The knowledge agent's answer limit (`max_tokens: 80` for `knowledge_agent` in `configs/models.yaml`) cuts long answers short: the eight dashboards stop after five and the stitching steps stop after step 3. About 250 would let them finish; short answers stay short.

Files added or changed

- `app/knowledge/retrieval/retrieval_pipeline.py`: sends the next pieces of a section, and the always-sent sections.
- `configs/knowledge.yaml`: the settings above.
- `src/api/app.py`: switches off Windows efficiency mode when the API starts.
- `src/adapters/llm/provider.py`, `app/knowledge/vector_store.py`, `configs/models.yaml`: keep the AI models loaded.
- `ui/streamlit/components/metric_cards.py`: latency in seconds.
- `tests/unit/test_hybrid_retrieval.py`: two new tests.

How to try it

Restart the API and the UI, then ask the questions above in the chat.

Tests: `python -m pytest tests/unit/test_hybrid_retrieval.py -q`

## Knowledge Chat: Right Agent, Right Passages, Honest Status, Follow-ups

Five problems found in the knowledge chat test (4 Dec), now fixed.

Knowledge questions no longer go to the report agent

- Questions like "Which audit flag is raised when an MW port has an IF frequency but no MW Link Report entry?" or "How many points does a direct Wireline connection get in TX discovery scoring?" contain report words (audit, node, VLAN, 5G, link), so the report matcher took them and the user got a report instead of an answer.
- Now a question about how NETIQ works (which flag is raised, how many points, who may approve, which columns, "if ... / when ... / for a 5G ...") goes to the documents. This only happens when nothing in the question points at data: no circle, no site or record ID, no "this site", no date such as "last week", and it does not start with show / list / give.
- Checked on all three test sets: knowledge questions sent to reports went from 19 to 0 (128 document questions), 8 to 1 (the team's 431 knowledge questions) and 10 to 0 (the 698 orchestrator questions). No question that was routed correctly before is routed wrongly now.

The right passage is no longer thrown away

- Every passage had to be very close to the question (distance 0.42) to reach the AI. That often removed the passage the search had ranked first, although it held the answer.
- Now 0.42 only decides whether the question can be answered at all (its closest passage must be that close). The other passages may be up to 0.60 away. Questions the documents do not cover are still turned down exactly as before.
- Checked on 118 document questions: the right passage is among the 5 sent to the AI for 85% of them, up from 70%.
- Asked end to end with the AI model (128 document questions): correct answers went from 84 to 93 and wrong "Insufficient Evidence" replies from 22 to 14. All 10 questions the documents do not cover are still turned down. The answers that changed for the worse were checked by hand: they were already wrong before, so no right answer became wrong. The AI reads about 180 more tokens per question, with no measurable slowdown.

Refusals and failures are no longer reported as success

- When the AI says the documents do not answer the question, the reply status is now NO_MATCH instead of SUCCESS.
- When the AI model does not answer (Ollama down or too slow), the status is ERROR and the user reads "The AI model is not responding right now, so I can't write an answer. The most relevant passage from the documents is: ..." followed by that passage in readable form, instead of a raw piece of text.

Follow-up questions now work

- The chat already worked out the short history for a follow-up ("What is its purpose?"), but it was never given to the knowledge agent. Now it is: the agent sees the last exchanges, and the search looks for the previous question together with the new one.
- A word like "its" or "it" late in a longer question ("What is NETIQ, and what are its objectives?") refers to that question's own subject, so it no longer counts as a follow-up.
- Answers that failed ("INSUFFICIENT_EVIDENCE", "The AI model is not responding") are left out of the history.

The server no longer freezes during a search

- The document search (embedding and reranker) ran inside the server's main loop, so while one user's search ran, every other user waited. It now runs in a separate worker thread.

Settings

- `configs/knowledge.yaml`: `max_passage_distance` (0.60) under `validation`, next to `max_distance` (0.42).

Files added or changed

- `app/orchestrator/chat_service.py`: routing rule for questions about how NETIQ works, NO_MATCH / ERROR status, history to the knowledge agent, search in a worker thread.
- `app/knowledge/retrieval/retrieval_validation.py`, `retrieval_pipeline.py`, `configs/knowledge.yaml`: the two distance limits.
- `app/llms/knowledge_agent.py`: uses the earlier chat only to see what "it" or "that" refers to.
- `src/schemas/chat.py`, `src/api/routes/conversations.py`: the history travels with the question.
- `src/session/history_policy.py`: the "its" rule and the failed-answer markers.
- Tests: `tests/unit/test_hybrid_retrieval.py`, `test_session_memory.py`, `test_knowledge_grounding.py`, `tests/workflow/test_chat_and_export_api.py`, `test_conversation_api.py`.

How to try it

Restart the API and the UI. Ask "Which audit flag is raised when a RAN service's best VLAN match is only 65%?", then in a new chat ask "What is NETIQ?" followed by "What are its objectives?".

Tests: `python -m pytest -q` (one test fails because `configs/models.yaml` has `think: True` while the test expects False; that setting belongs to the knowledge agent owner).

## Server Settings: Complete Example File and Ollama Address

- `.env.example` now lists every setting the chatbot reads, with its default and a one-line note: where it runs, NETIQ address and tokens, NETIQ login, Ollama, the log and chat-memory files, and the chat screen's own settings. Copy it to `.env` on the server and fill in the values from section 5 of `deploy/SERVER_PREREQUISITES.md`.
- `OLLAMA_BASE_URL` in `.env` now works. Before, `ollama_base_url` in `configs/models.yaml` always won, so setting it in `.env` did nothing, and two parts of the code read one value while three read the other. Now the `.env` value, when set, is used everywhere. Without it nothing changes.
- The chat screen does not read `.env`; its settings are set in its own window before starting it (listed at the end of `.env.example`).

Files changed: `.env.example`, `src/settings/loader.py`, `deploy/SERVER_PREREQUISITES.md`, `tests/unit/test_sample_configs.py` (one new test).

## Orchestrator Test Set: New Questions from the NETIQ Team (7 Dec)

- The 33 questions the NETIQ team sent on 7 Dec are saved as received in `tests/datasets/netiq_questions_2026-12-07.csv`.
- The 32 unique ones (one was listed twice) are added to `tests/datasets/orchestrator_testset.jsonl` as cases ORC-0699 to ORC-0730, so the set now has 730 cases. Each case gives the agent and report we expect, the circle and other filters, and the team's expected answer. A note on each case says what the chatbot does today.
- Today 5 of the 32 are fully right, and 7 more reach the right report or agent but give an incomplete answer. Most of the rest are data questions that need things the chatbot cannot do yet: count or group rows, filter by site ID, vendor or date, and recognise all NETIQ circles (only 8 are recognised).

## Orchestrator Test Set: Expected Results, Test Runner, Excel Test Bank and Must-Pass Tests

- **Expected results filled in.** 716 of the 730 cases in `tests/datasets/orchestrator_testset.jsonl` now say what should happen. That covers the agent and report, the circle and vendor filters, and the status. The 14 cases left are small talk and pasted SQL, where any polite reply is fine. Questions no NETIQ report can answer, such as trends, KPIs, EMF or impact analysis, must get a clear "not supported" reply or one clarifying question, never a random report. Stitching questions must say "not available yet", because our setup for NETIQ's stitching report is not finished.
- **Test runner.** `python -m scripts.eval_orchestrator` sends every case through the chatbot with sample (MOCK) data and prints pass/fail per case type and per agent. It replays earlier turns for follow-ups, uses the case's user circles, and can simulate failures: NETIQ down, timeout or bad reply, no data, AI model down, document index missing. Without `--llm` the AI model is replaced, so document answers are checked only for reaching the right agent. Add `--llm` when Ollama is running.
- **Excel test bank.** `python -m scripts.eval_orchestrator --excel docs/NETIQ_Orchestrator_TestBank.xlsx` writes every case with its expected and actual result, a summary and a short guide. The summary uses formulas, so Excel works out the numbers when the file is opened. Excel files are hidden from GitHub Desktop on this machine (`.git/info/exclude`); add the file with `git add -f` to share it.
- **Must-pass tests.** 32 important cases are marked `"must_pass": true` and run in the normal test suite (`tests/workflow/test_orchestrator_testset.py`). They cover the main reports with a circle, Hinglish and typo questions, document questions, refusals, attack questions, follow-ups, circle access, services being down and over-long questions.
- **Result today, without the AI model:** 391 of 730 cases pass (54%), and 72% reach the right agent. The biggest gaps:
  - 156 data questions go to the document search instead of a report.
  - Counts, groups and percentages are not supported.
  - Site ID, vendor and date are not used as filters.
  - Only 8 circles are recognised.
  - Reports without an API, and NETIQ being down, give a server error instead of a plain message.
  - Requests to change data, such as "clear the stitching cache", go to the document search instead of getting the "NETIQ is read-only" reply.
- **After Prince's intent step (commit 7842bdb):** the same run gives 246 of 730. Without the AI model, the intent step stops most data questions (251 cases) before they reach a report. The test runner and the chat tests now use a stand-in AI model (`chat_service_without_model()`), so results don't change from run to run. 4 must-pass cases are marked as known failures until the intent step handles them (listed in `tests/workflow/test_orchestrator_testset.py`).

## Business Rules: What NETIQ Words Mean and How NETIQ Counts Them

- **What it is.** `configs/business_rules.yaml` holds 55 rules, one for each business word in the NETIQ team's real questions, such as orphan RAN site, capacity matched link, C-Band or new site. Each rule says:
  - what the word means;
  - how NETIQ counts it;
  - which NETIQ report and columns hold it;
  - whether the AI can fetch it today;
  - what the AI should say where something is missing, unclear or in conflict.
- **Where the rules come from.** NETIQ's own code comes first, so the AI's numbers match the NETIQ screens. Then come the Solution Document and the NETIQ team's expected answers. Where NETIQ has no rule (for example C-Band), the file says the rule is ours. The working sheet is `docs/NETIQ_Business_Words.xlsx` (kept on this machine only); change both together.
- **Finding the rules for a question.** `load_business_rules().find(question)` returns the rules whose words appear in the question. It also returns rules the expected answer needs though the question does not name them; for example "all the details of a site" also brings in boards and MW nodes.
- **Checks.** The file is refused when it loads if a rule:
  - has a gap but no "what the AI does";
  - uses an unknown code or field;
  - repeats an ID;
  - links to a rule that does not exist.
- **Tests.** `tests/unit/test_business_rules.py` checks that:
  - each of the 82 real example questions finds its rule;
  - general questions such as "What is NetIQ?" find none;
  - bad files are refused.
- **Not done yet.**
  - The agents do not use these rules yet. The next step is to add the matching rules to the agent's instructions.
  - Five important words (new site, removed site, duplicate site, AI-inferred site, capacity matched link) need NETIQ APIs that are not on our allowed list.

Files: `configs/business_rules.yaml`, `src/schemas/business_rules.py` (new), `src/settings/loader.py` (new `load_business_rules`), `tests/unit/test_business_rules.py` (new).
