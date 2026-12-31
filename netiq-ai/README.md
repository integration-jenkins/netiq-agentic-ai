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
- Never logged: passwords, tokens, cookies, session IDs and API keys. They are replaced with `[REDACTED]` wherever they appear, even inside a URL or an error message. The question text is not logged either, only its length; the one exception is `sql_queries.log`, which shows the question next to its SQL. Library lines that print full URLs are switched off, because the NETIQ login can send the password in the URL.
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
| `sql_queries.log` | every query the SQL Agent wrote: the question, the SQL, the rows and the time it took, as plain text |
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

Factual knowledge answers use hybrid keyword and vector retrieval over the approved Markdown knowledge documents, followed by relevance checks and a grounded answer prompt. The chatbot does not load fixed-Q&A JSON or substitute saved answers. Questions that match a registered report continue through the report route; other knowledge questions are answered from retrieved evidence, or return an insufficient-evidence response.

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

## Report Questions: Honest Report Choice and Checked NETIQ Calls

- **Plain answers when a report call fails.** NETIQ might be down or slow, send a bad reply, or a call might be blocked. In each case the user gets a short, plain message with a reference number, not a server error. NETIQ's own error text is never shown to the user.
- **Honest report choice.** The chatbot picks a report by matching the words of the question against each report's name and a few column words. Rare words count more.
  - When two reports fit equally well, it asks which one the user means.
  - When no report fits, it says so. There is no "default" report any more.
  - Some reports can't be fetched yet. For these, the reply is "I can't get this yet", with the reason.
- **Every call is checked before it is made.** The chatbot writes a small plan and checks that:
  - the report exists;
  - its exact NETIQ API is on the allowed list;
  - the user may see the circle.
  - It also drops any filter the report does not support, tells the user which one was dropped, and keeps the page size within the limit.
  - Questions that go straight to the database run only when the setting switches them on. Being an admin does not get around this.
  - A comparison is one checked call per circle.
- **Reports that share one NETIQ address.** The eNodeB, gNodeB, BTS, SRAN and Ghost Node reports all use the same NETIQ address. Each one now sends its node type, so NETIQ returns the right nodes.
  - Three MW reports (Configuration Validation, All Validation and MIDS Validation) come from a separate NETIQ dashboard API. That API is on the allowed list (read-only), but we don't yet know the values NETIQ's own screen sends for each view.
  - They now say "I can't get this yet". Before, they showed the Planned vs Configured table under the wrong name.
- **Business words NETIQ can't give us.** If a data question uses a word from the business rules that NETIQ can't give, the chatbot says so plainly and calls no report. That covers three kinds of word:
  - words NETIQ holds no data for, such as EMF, SCFT or availability;
  - words NETIQ has no API for, such as import failures;
  - words whose NETIQ API we are not allowed to call yet: new, removed, duplicate or AI-inferred sites, and capacity matched links.
- **Test set changes.** 17 cases expected data that the chatbot cannot honestly give. They now expect the "I can't get this yet" reply:
  - the 3 MW reports above (7 cases);
  - new sites, removed sites and capacity matched links (8 cases);
  - stitching (2 cases).
- **Result before Prince's intent step was merged, without the AI model:**
  - 529 of 730 cases pass (72%), up from 391.
  - Data questions that reach the right report: 321 of 486, up from 185.
  - Wrong report picked: 42, down from 84.
  - Server errors: 0, down from 20.
  - All must-pass tests pass.
- **Still open:**
  - 16 cases got worse. The main ones:
    - "4G and 5G cells" now asks which one, instead of showing only 4G.
    - "X inventory with Y" sometimes picks the Y report.
    - A few vague questions.
    - "ka" in Hinglish is read as the Karnataka circle.
  - 57 data questions still go to the document search instead of a report.
  - The 3 MW reports above could be served if NETIQ's planned-vs-configured dashboard API were added to the allowed list. This needs a check with the Java team first.
  - Filters a report does not support are dropped, not applied, until the report data tools are built.
- **After merging Prince's intent step:**
  - The intent step now runs before the report choice. It is switched on by default, and it calls the AI model when its own rules can't decide.
  - Our tests and the test runner swap that AI model for a stand-in that always fails, the same way Prince's tests do. So they never call Ollama, and the results are the same on every run. Add `--llm` to the test runner to measure with the real model.
  - **Follow-ups work again.** "Now the same for Punjab" names no report. The report step now uses the report the intent step carried over from the earlier question, so it shows the same report for Punjab. Before this fix, these follow-ups were sent to the documents. A short answer to a question we asked is now read together with that question. Examples: "UE" after "Uttar Pradesh: UE or UW?", and "4G" after "Show cells in Delhi" got "Which report do you mean?". So "4G" shows 4G cells for Delhi. When the report choice asks which report, it now tells the intent step it asked, the same way the intent step records its own questions. Only the short answers the intent step knows count: east/west/UE/UW, vendor names, RAN/MW/UBR/FTTH, 2G–5G and the like.
  - **Fixes from testing the NETIQ team's real questions:**
    - **Two new report setups**, both on NETIQ APIs that are already allowed:
      - **RAN - Site Inventory** (`ran-site`, one row per RAN site). Questions about RAN site counts, like "total RAN sites" or "sites in MH", now get this report instead of the node list.
      - **MW - Orphan RAN Site Audit** (`txn-orphan-ran-sites`).
      - Their columns are taken from NETIQ's Java export settings. There are now 59 reports, up from 57.
    - **"RAN" in a report's name only picks RAN reports.** In an MW or AI report's name it names the subject, not the domain. So a general "audit results for RAN" question asks which report instead of guessing the orphan audit.
    - **"total number of…" counts as asking for data.** So "total number of AI-inferred sites" gets the plain "I can't get 'AI-inferred site' yet" answer instead of going to the documents.
    - **A site asked for by its Site ID** (42326_DL, 452047_Gj, BH-BHI04) gets "I can't look up one site by its Site ID yet". Reports can't be filtered by site yet, so it no longer shows a list of other records.
    - **Traffic carrying sites:** the answer adds a note that NETIQ has no data for this word, as the NETIQ team asked.
    - 5 test-bank cases now expect the RAN Site report for site counts. No case got worse.
  - With the AI model off, 305 of 730 cases pass:
    - On 246 questions the intent step can't decide without the model. These are keyword questions, "which / are there" questions, and anything with "vs".
    - On 56 questions with filters or counts, it answers "pending".
  - 4 must-pass cases are marked as known failures until the intent step handles them.

Files: `app/llms/report_selector.py`, `app/orchestrator/planner.py`, `app/orchestrator/chat_service.py`, `src/schemas/execution_plan.py`, `src/adapters/netiq_http/client.py`, `configs/reports/ran/` (5 node reports), new `configs/reports/ran/ran_site_inventory.yaml` and `configs/reports/mw/mw_orphan_ran_site_audit.yaml` (plus `configs/reports/catalog.yaml`), `tests/datasets/orchestrator_testset.jsonl`. New tests: `tests/workflow/test_report_call_errors.py`, `test_report_choice.py`, `test_plan_checks.py`, `test_business_word_refusals.py`, `tests/unit/test_shared_report_codes.py`; updated: `test_structured_planner.py`, `test_report_selector_catalog.py`, `test_netiq_benchmark_dataset.py`, `test_chat_and_export_api.py`, `tests/workflow/test_orchestrator_testset.py`, `scripts/eval_orchestrator.py`.

## LIVE Mode: Real Answers from NETIQ

The chatbot can now answer report questions with real data from NETIQ instead of stand-in data. MOCK (stand-in data) is still the default, and the tests always use MOCK.

- **How to switch it on:** put `NETIQ_API_MODE=LIVE` in `.env` and restart the app. `NETIQ_API_BASE_URL` says where NETIQ runs.
- **No login token needed.** NETIQ's report APIs need no login today, so `NETIQ_API_AUTH_TOKEN` can stay empty. If it is set, it is sent.
- **The request NETIQ expects.** The report call is sent the way NETIQ's own screen sends it. The circle goes inside the filters, which is the only place this NETIQ build reads it. Vendor and technology go inside the filters too. Empty lists are sent instead of nothing, because NETIQ fails on a missing list.
- **NETIQ's errors are shown honestly.** When NETIQ says "no data", the answer says no records were found. When NETIQ reports its own error, the user is told NETIQ could not produce the report right now. NETIQ's raw error text is never shown.
- **Only checked reports use LIVE data.** A new script, `python -m scripts.verify_live_apis`, calls each allowed report once for 1 row, read-only, and checks that every column we show is in NETIQ's reply. With `--write` it marks the reports that pass as checked. A report that is not checked answers "not enabled for live data yet".
  - On the local NETIQ: 52 reports checked. 18 pass, 27 had no local data to check, 7 failed.
  - The 16 that pass: MW nodes, MW VLAN, MW sites, MW node validation, MW transmission links, MW capacity hop, MW hardware validation, RAN nodes, ghost nodes, eNodeB, gNodeB, BTS, SRAN, wireline ports, 2 AI reports, and (after the fixes below) the MW transmission link TXN variant and the daily network change summary.
  - The 7 that fail: 5 give a server error in NETIQ, and 2 report codes are not in this NETIQ build.
  - Run it again on the server: the server's data decides there.
- **Circle safety fix.** NETIQ's report APIs need no login, and a call without a circle gets every circle. So a user who may see several circles, but not all, must name a circle. Without one, the chatbot asks "Which circle do you want?" and does not call NETIQ. A user with one circle gets that circle without asking. A user who may see all circles can still ask for PAN India.
- **Circle names now use NETIQ's own codes.** "Mumbai" was read as MH (Maharashtra), so a Mumbai question showed Maharashtra's data. Mumbai is its own NETIQ circle, MU, and Karnataka is KK, not KA. The chat, the planner and the SQL safety check now all take the code from NETIQ's own list of circle names. A Maharashtra user's SQL can no longer reach Mumbai. The circle access check compares names the same way, so "Punjab" and PB count as the same circle. 34 test-set cases and 3 benchmark questions expected MH for Mumbai or KA for Karnataka; they now expect MU and KK. With the AI model off, 304 of 730 cases now pass, down from 305: "audit fail trend MU 3M" now sees Mumbai and needs the AI model to answer, and with the model it passes.
- **Clearer reply for "PAN India and AP".** One answer for PAN India plus a circle is not built yet. The reply used to say "Conflicting or unsupported geographic circle scope". Now it says it can show one of them and what to ask instead, for example "for AP circle" or "for PAN India". Leaving a circle out ("except Delhi") gets its own plain reply.
- **Tested on the local NETIQ:** the NETIQ team's 32 questions and 9 benchmark questions. Answers came from real data, for example 24,113 MW sites and 23,183 capacity hops in BR. Only read-only report calls reached NETIQ.
- **For the Java team:**
  - NETIQ's report APIs are open without login, and a caller without login sees all circles.
  - The MW link scheduler trigger (a write action) is open without login. The chatbot never calls it.
  - NETIQ applies the vendor filter on 11 reports and ignores it on 7 (for example MW nodes). The vendor name must match NETIQ's spelling exactly: "Nokia" finds 3,842 eNodeBs in BR, "NOKIA" finds none.
  - 5 reports give a server error.
- **Answering "Which circle?" with just the circle.** After the chatbot asks "Which circle do you want?", a reply of only "DL", "Delhi" or "in DL" now gets the report for that circle. The user does not have to ask the whole question again.
- **Answering "Which one do you mean?" with the report name.** When a question fits two reports, the chatbot asks which one. A reply like "Capacity hop" or "MW - Capacity Hop" now gets that report, for the circle in the first question. Before, the reply was read as a new question and went to the documents, or was used as a filter on the last answer.
- **More ways to answer and follow up (10 Dec, after the commit).** Found by trying real multi-turn chats:
  - "Which one do you mean?" can be answered by place ("the first one", "second", "1", "option 2") or a short word ("the 4G one", "5G"). These used to go to the documents, or ask the same question again.
  - A new circle for the same report in other words: "and for MH", "now UP East", "DL too", or just "MH". These used to get "please rephrase" or a documents answer.
  - "How many are there?", "how many records?", "show total count" right after an answer now give NETIQ's total for that answer (for example 3,842 eNodeBs in BR), without a new NETIQ call. A new question like "How many 5G cells at site 42326_DL?" is not affected.
  - **Two circles in one question ("eNodeB in BR and DL") used to return every circle without saying so.** Now the chatbot asks for one circle at a time. The same for "BR and DL" as the answer to "Which circle?".
  - "show only Nokia" asks NETIQ again with that vendor when NETIQ applies the vendor filter for that report (11 reports), so the total is right (3,842 Nokia eNodeBs in BR). For the other reports it can only filter the rows on screen (for example 50 of 3,842), and the answer now says so. "just Nokia" works like "only Nokia".
  - "just 5G" or "only 2G" after a cell or node answer switches to that technology's report for the same circle (4G cells to 5G cells, eNodeB to gNodeB or BTS). Before, it filtered the 4G rows down to nothing.
  - "explain that" or "what does this mean?" right after a report answer explains that answer: which NETIQ report, what it holds, its circle and filters, and how many records NETIQ has against how many are shown. No new NETIQ call. After a documents answer it is not used.
  - A node word that fits the report is no longer refused: "cells for Delhi eNodeB nodes" gets the 4G cell report, "FTTH OLT port inventory" gets the FTTH port report.
  - Asking for a circle the user may not see now gets a plain chat answer ("You don't have access to circle MH. You can ask about BR, DL.") instead of an error box.
  - The Hinglish word "ka" ("DL1234 ka PCI") was read as the Karnataka circle. It no longer is.
  - With the AI model off, the test set now passes 328 of 730 (was 324).
- **The Excel button now gives every record, not just the first page (11 Dec).** Before, the Excel file held only the rows in the chat table (for example 50 of 178). Now, for a live answer with more records, NETIQ builds the full file itself with its own export (`POST /api/nodes/{reportType}/export`). It uses the same report, circle and filters as the answer.
  - Only this one export call is allowed. The export job (`async-job`) and the scheduler stay blocked, because they write a job and a file on NETIQ's server.
  - It is used only for live answers from the node report API (RAN nodes, cells and similar) with up to 5,000 records (`export` in `configs/limits.yaml`; since 29 Dec up to 150,000 and for every report, see the end of this file). On the local NETIQ, 178 records took about 12 seconds and 3,842 took 110 seconds.
  - Sample data, comparisons, rows filtered on screen ("only Nokia" on shown rows), bigger answers, or a NETIQ export that fails all get the chatbot's own file as before. That file now says, in its Metadata sheet, when it has only the first rows ("only the first 50 of 3,842 records").
- **The NETIQ dashboards are now chatbot reports (11 Dec).** Ask "show the RAN dashboard for Bihar" or "total sites on the dashboard in bihar" and the chatbot shows NETIQ's dashboard tiles as a table: Section, Title, Value, Prev Value, Change Percent. The tiles cover total, new, updated and removed nodes, sites, cells, links, hardware and NMS. "txn dashboard punjab" or "microwave dashboard" gives the Txn dashboard.
  - New reports `RAN_DASHBOARD` (`GET /api/dashboard/RAN`) and `MW_TXN_DASHBOARD` (`GET /api/dashboard/Txn`). The reply reader can now read nested tile lists (`rows_path: summary.*.kpis` with `group_field`).
  - No Redis is needed on our side. NETIQ keeps its own copy in Redis, rebuilds it after each data load and keeps it up to 36 hours. If it has no copy, NETIQ builds the dashboard live, which can take longer than the chat waits (15 seconds).
  - The RAN dashboard passed the live check on local NETIQ (Bihar: 56 tiles, under 1 second). The Txn dashboard could not be checked locally: NETIQ was still building it after more than 5 minutes. Check it on the server with `python -m scripts.verify_live_apis --ids MW_TXN_DASHBOARD --write`.
  - Vendor questions on the dashboard are refused for now. The live check can't tell whether a tile report filters by vendor, because tiles always come back, with zeros if nothing matches.
  - "What is the total number of RAN sites displayed on the dashboard?" now gets the RAN Dashboard instead of the RAN Site report.
  - Files: new `configs/reports/ran/ran_dashboard.yaml`, `configs/reports/mw/mw_txn_dashboard.yaml`, `data/fixtures/ran_dashboard.json`, `data/fixtures/mw_txn_dashboard.json`; `configs/reports/catalog.yaml`, `src/adapters/netiq_http/response_adapters.py`, `src/schemas/metadata.py`, `src/adapters/netiq_http/client.py` (a report's own sample file), `app/llms/report_selector.py`, `configs/allowed_apis.yaml`, `configs/business_rules.yaml`, `tests/datasets/orchestrator_testset.jsonl`; new test `tests/workflow/test_dashboard_reports.py`, updated `tests/workflow/test_report_choice.py`, `tests/security/test_write_api_block.py`.
- **16 more NETIQ read APIs are now chatbot reports (11 Dec).** New: GPS audit, hardware audit, NMS servers, stitching bill of quantity, daily change trend, stitching summary, and 10 AI summaries (MW degradation, RAN upgrade, baseline audit and others). A summary report is picked only when the question says "summary" or "overview", so "show ran upgrade sites" still gives the full list. Each API now gets its own parameter names and request shape. The live check now also asks NETIQ for a circle that doesn't exist: if the answer is the same, NETIQ ignores the circle and the report stays off, so no user sees other circles' data. On the local NETIQ, 8 pass, 6 have no data to check, and 2 (RAN duplicate summary, daily change trend) ignore the circle. Adding reports no longer changes how old questions are matched.
- **Every NETIQ audit type is now a chatbot report (11 Dec).** 21 new reports: 14 RAN audits (duplicate IP, duplicate node, 2G/4G/5G duplicate cells, nomenclature, site ID check, mapping rules and others) and 7 MW (TXN) audits (non-matched frequency, hop type and channel bandwidth, orphan nodes and links, missing links, duplicate nodes). Ask by the audit's name, for example "duplicate ip audit bihar" or "mw orphan nodes bihar". Because these audits share common words, they are picked only when the question names them, so all other questions get the same report as before. Audits with no data on the local NETIQ have no fixed column list yet: the chat shows the fields NETIQ sends. On the local NETIQ, 6 pass, 14 have no data to check, and 1 (missing remarks) gives a NETIQ error.
- **NETIQ Network Health tiles are now chatbot reports (11 Dec).** 14 new reports, one per tile: nodes missing a name, nodes with no cell, nodes with no link, cells missing EARFCN or TAC, links with no traffic, orphan links, degraded RSL links, nodes missing Abis / M-plane / U-plane / C-plane IPs, and IPs missing a gateway or VLAN. Ask by the tile's name, for example "nodes missing name bihar". NETIQ serves all tiles from one API; each report sends its tile's name with the request. On the local NETIQ, 2 tiles have data and pass; the other 12 have no local data. They are kept and switch on when the live check is run on the server. Reports with no local data are never removed.
- **The lists behind the dashboard tiles are now chatbot reports (11 Dec).** 28 new reports: new, updated, removed and non-uniform nodes; new, updated and removed hardware and hardware missing a serial number; new, updated and removed sites, stand-alone sites and sites with no GPS; new, updated, removed and non-uniform cells and cells missing LAC; new, updated and deleted NMS; new, updated, removed and modified links. Ask by the tile's name, for example "new nodes in bihar" or "new 5g cells bihar" (2G/4G/5G goes to NETIQ as a filter). On the local NETIQ, new and updated nodes have data and pass; the rest have no local data and switch on when the live check is run on the server.
- **Look-ups by ID are now chatbot reports (11 Dec).** Ask with an ID: "show topology of site XYZ123" (the site's stitched links), "site map for site XYZ123" (the site's details), "which sites depend on node NODE42", and "degradation trend for link LNK7". Before this, any site, node or link ID in a question made the chatbot stop. Without an ID, the chatbot asks for one. The ID is made safe before it goes into the address, so it can't change which NETIQ API is called. These APIs take no circle, so they are only for users who may see every circle; other users are told why. On the local NETIQ, site topology and site map pass; dependent sites and link trend answer but have no local data.
- **The circle check found one older report that leaks circles (11 Dec).** Rechecking all working reports with the new circle check showed that NETIQ ignores the circle for "Wireline - Port Inventory", so a user would see every circle. It is now switched off until the Java team fixes the circle filter. 18 NETIQ APIs are now marked as checked and working.
- **Every working report tested end to end against NETIQ (11 Dec).** Each working report was asked a real question in the chat, and the answer was compared with a direct NETIQ call using the same filters: the same record count, the same rows and the same circle. One problem was found and fixed: "planned vs configured summary" was refused as a comparison of two things because of the word "vs". A report whose own name has "vs" in it now just runs. Two date-and-time fields change on every NETIQ call, so they can't match between two calls. That is how NETIQ works, not a chatbot error.
- **Three chat fixes found while writing the test-question list (14 Dec).**
  - "non-matched channel bandwidth" now finds its report even without the word "hop".
  - Typing "next page", "previous page" or "page 3" shows that page of the last report, with the same circle and filters.
  - A new report asked for later in a chat keeps the chat's circle: "now show hardware audit" after a Bihar question shows Bihar. Saying "for all circles" still shows every circle.
  - The table's **Next Page** button now works. The chat keeps only the page NETIQ sent (50 rows), so page 2 used to come back empty. Now a page the chat doesn't have is fetched from NETIQ with the same report, circle and filters. Searching the table still searches only the rows on screen.
- **Checked with the AI model on, and ready for the server install (14 Dec).**
  - With the model on, "gps imputation summary" and "daily network change summary" were refused, because the model read "summary" as a calculation the chatbot can't do yet. A question that names one of NETIQ's ready-made summary reports now just runs it.
  - With the model on, "planned vs configured summary" asked for "both comparison operands". A "vs" that is part of a report's name is no longer read as a comparison anywhere.
  - `requirements.txt` asked for chromadb 0.5.23, but everything is tested with 1.5.9, so the server install stopped with a version clash. It now allows 1.5.
  - `constraints.txt` (exact package versions) and `deploy/SERVER_PREREQUISITES.md` (server setup guide) were never in git. They are now. `pyspellchecker` 0.9.1 (spelling correction) is added to `constraints.txt`.
- **Six questions from the regression list now reach their answer (14 Dec).**
  - Questions about using NETIQ itself go to the documents, with the AI model on or off: login trouble, "Why can I only see some circles?", "Can I schedule…", a Hinglish "…ka matlab kya hai", and short meaning questions like "What is BCCH?". Before, the model asked to clarify or the rules gave up.
  - "which nodes have no name in bihar" now gives the "Nodes Missing Name" report. When the rules find exactly one report for a data question, a clarifying question from the AI model no longer blocks it. The rules' own clarifying questions are kept.
  - The documents don't explain BCCH (the glossary isn't written yet) or emailing scheduled reports, so those two questions honestly reply that no document covers them.
- **Questions typed the way people really ask now get their answer (14 Dec).** In a live check with the AI model on, 14 of 48 everyday questions got the wrong report, a clarifying question or a document search.
  - Everyday words now pick the right report: "nodes with missing names", "frequency mismatch hops", "hop type mismatch", "bandwidth mismatch", "nodes without cells", "which nodes were updated", "mapping rule check", "4G eNodeB list" (eNodeB, not 4G cells).
  - "how many nodes are there in bihar" and "nodes in bihar" now give the RAN Node Inventory. A common word still picks a report when it is that report's whole name and no other report fits as well.
  - Hinglish "ka" ("bihar ka node inventory") is no longer read as Karnataka. Only a capital "KA" after "in", "for" or similar means Karnataka.
  - Hinglish follow-ups in the same chat now work: "sirf nokia wale dikhao" (only Nokia), "total kitne hain?" (the total), "ab delhi ke dikhao" (same report for Delhi). "now show punjab" and a bare "delhi" also switch the circle.
  - Just a report's name ("missing parameter predictions") runs that report, even when the AI model wanted to ask a question.
  - "site map of <site ID>" now finds the site ID without the words "site id".
  - "how fresh is the data in NETIQ?" and "when was the data last updated" go to the documents.
  - "thanks" gets "You're welcome!" instead of the hello message.
  - Dates: "last 3 months", "past 2 weeks" and Hinglish "pichle 2 hafte", "pichle 5 din" are now understood as dates. Before, they were ignored and the chatbot showed every record as if the date had been applied. Filtering by date is not built yet, so a question with a date now gets a plain "I can't filter by date yet" reply, not a technical message. When the question also asks for data NETIQ can't give (for example removed sites), that more useful reply comes first. (Since 23 Dec dates do filter: see "Dates Without a Column Name".)
  - A second round of 56 everyday questions found 9 more misses, now fixed:
    - More everyday wordings pick the right report: "MW links with degraded RSL", "IPs without gateway" (or VLAN), "standalone sites" (and standalone RAN sites, standalone sites without GPS), "4G duplicate cells" (also 2G and 5G, without the word "audit"), "hardware without serial number", "end to end service report" (also "e2e"). Before, the first one showed all MW links with no warning.
    - "dependent sites for site <ID>": NETIQ looks this up by an L2 POP or L3 AGW node, so the answer now asks for the node ID, not "filtering not ready yet".
    - "how do I filter a report by vendor" (and sort, search, export, download, share) goes to the documents.
    - "add a new node in bihar" and "create site <ID>" are now refused (NETIQ is read-only). Before, the first one showed the New Nodes report. "add the 5G cells too" still works as a follow-up.
    - On this local machine, 21 of the 56 questions name reports whose NETIQ API has no local data, so they reply "not enabled for live data yet". This is expected: they unlock on the server once `verify_live_apis --write` finds data.
  - "how many nodes are there in bihar" (and "kitne", "count", "number of", "total") now starts the answer with the number: "There are 31,178 records in RAN - Node Inventory in Bihar. Here are the first 50." The table stays below.
  - Replies now read like a person wrote them, not a system log:
    - Report answers say "Here's RAN - Ghost Node in Bihar: 687 records in total. Showing the first 50 below." instead of "Retrieved 50 records for 'RAN - Ghost Node' for circle 'BR' (Total matching: 687)". Circles are named (Bihar, not 'BR'), and a vendor filter is mentioned ("only Nokia").
    - No records: "I found no records in … Try another circle or a related report."
    - Excel: "Your Excel file is ready. Click the Export button below to download it." The internal result ID and the API path are no longer shown.
    - Nothing in the documents: "I couldn't find an answer to that in the NETIQ documents I have…" instead of "INSUFFICIENT_EVIDENCE: …". The "SCOPE_LIMIT:" labels are gone from the other messages too.
    - Something not built yet (grouping, top N, trends): says what can't be done and what to ask instead, not "operations=['LIST'] … pending WBS 3.8-3.10".
    - Access denied: "you're not authorized to access circle 'DL'. Your login covers Bihar (BR). Please ask your NETIQ admin…" instead of a Python list.
    - A report that isn't switched on: "I can't show … yet: it isn't switched on in the assistant, because NETIQ's data for it hasn't been checked."
    - Hello, "show data", SQL and the read-only reply are shorter and friendlier. The hello example now asks for data that exists ("ghost nodes in Bihar").
    - "delete these ghost nodes" now gets the read-only reply. Before, it got the SQL message.
  - New test file: `tests/workflow/test_realistic_questions.py`.
  - The 6 tests that had been failing for a while now pass, so the full suite has no failures (976 pass). None was a chatbot bug:
    - 2 intent tests asked "Show network changes over the last seven days", which the rules now understand without the AI model, so the model failures they check never happened. They now ask a question that still needs the model.
    - The FTTH test: "Show FTTH inventory" still gets "which FTTH report?", but the report picker asks it now. "network changes" now names the Change Details report.
    - 2 model-setting tests still expected 512 tokens; the setting was raised to 1024 on 8 Dec.
    - The model-list test failed only in the full run: the AI model connection was reused after its event loop had closed. The connection is now made again for each event loop (`src/adapters/llm/provider.py`). The server runs one loop, so it never saw this.
- **Every NETIQ read API is now allowed; every API that changes data is blocked (11 Dec).** Before, only 13 NETIQ APIs were on the allowed list. Now all 117 read APIs are there: dashboards, audits, AI screens, stitching, map, deleted records, import status and more.
  - A new block list (`blocked_apis` in `configs/allowed_apis.yaml`) holds the 52 NETIQ APIs that change something: data imports and uploads, refreshes, cache clears, the scheduler, the export job, AI training and settings. The SQL console and the server logs are on it too.
  - The block list is checked first, so a write API can never get through, even if an allowed API path happens to look like it. Spelling tricks such as capital letters or extra slashes don't get past it either.
  - A few read APIs are left out on purpose: two "any data" APIs that are too wide, one with no circle check in NETIQ, health checks, the login check, import logs, and the file downloads (they give the same data as the report APIs).
  - A newly allowed API still gives no answers yet. Each one first needs a report setup in `configs/reports/` so the chatbot can pick it and read its reply. Then it must pass `python -m scripts.verify_live_apis --write` on the server before it works live.
  - `scripts/generate_report_metadata.py` no longer rewrites `configs/allowed_apis.yaml`, so rerunning it can't remove these entries or turn live answers off.
  - Files: `configs/allowed_apis.yaml`, `src/adapters/netiq_http/allowed_api.py`, `src/settings/loader.py`, `scripts/generate_report_metadata.py`; new test `tests/security/test_write_api_block.py`.
- **API-first routing now also works when the AI model gives no answer (11 Dec).** The intent step leaves some plain report questions to the AI model ("4g cells bihar", "mw nodes punjab", "ghost nodes delhi"). When the model was off, busy or timed out, as on the server without a graphics card, these got "I could not reliably understand your request", and the API route was never tried.
  - Now the rules decide in that case. If exactly one report fits and the question asks for records, it takes the API route. Every usual check still runs: circle, vendor and node type, business words such as EMF, the Site ID guard, and the "not built yet" guard for dates, grouping and top N.
  - What the rules found is kept, so a vendor is never dropped. "nokia enodeb bihar" shows only Nokia; for 4G cells, which NETIQ can't filter by vendor, the answer says so.
  - Meaning questions ("Why do ghost nodes appear in Delhi?", "Ghost nodes kya hote hai") and questions no single report fits keep their old answers.
  - "Download Nokia eNodeB in Punjab" (new data, not the last answer) now runs that report, and the answer has the Excel button. It used to say "pending". An Excel request that no single report fits gets the plain "no report" answer, not the documents.
  - With the AI model on, the same questions are labelled "report" by the model almost every time, so the answers match. The fallback answers 8 that the model refuses or asks about, and shows a table for 8 reasoning questions ("config compliance TN Ericsson") where the model would ask a question.
  - With the AI model off, the test set now passes 383 of 730 (was 328), with no case worse. "Could not understand" answers fell from 247 to 157. Must-pass case ORC-0508 ("mw nodes punjab") is no longer marked as expected to fail.
- **Pune is read as Maharashtra (MH).** The NETIQ team's question "Retrieve MW capacity hop report for Pune" used to get every circle. Pune now means MH. Other cities are not added yet. With the AI model off, the test set is back to 305 of 730.
- **Two reports fixed so they can be checked again.**
  - MW transmission link (TXN variant): 2 signal-level columns were removed. NETIQ's reply for this report does not have them.
  - Daily network change summary: NETIQ sends one summary, not a list of rows. The chatbot now reads it as one row.
  - Only its 6 counts are shown: total changes, added, removed, changed, audits raised and audits cleared. NETIQ's code fixes the rest of this reply: the dates are always 29 and 28 July, the day-on-day changes are made-up numbers, and the date filter is ignored. The counts cover every change record NETIQ holds, not one day, and the answer now says so.
  - A report setup can now say "show only my listed columns" (`only_listed_columns`) and carry a note for its answers (`answer_note` in the catalog).
  - Both now pass the check on the local NETIQ and are switched on. Live answers: 23,183 TXN-variant links in BR, and the daily summary as one row.
- **No more "AI model is not responding" when several people ask at once.** On the server, which has no graphics card, one answer takes about 35 seconds. Up to 4 questions went to the AI model at once, and the ones waiting inside it ran out of time. This is the likely cause of what the testers saw; the server logs will confirm it.
  - Questions now take turns in the chatbot, where waiting is not timed (`LLM_MAX_CONCURRENCY` is now 1 by default).
  - One answer may take up to 120 seconds (was 60). The chat screen waits up to 300 seconds (was 120).
  - Someone asking alone sees no change: one question never sends two AI calls at the same time.
- **Why testers on the server got vague or no answers (server logs, 10 Dec).** It is not their laptops: everyone uses the same server.
  - The server runs code from before 8 Dec. It sends "cells in Bihar" to the documents ("no documents matched") and answers "Hi" with a NETIQ description. Today's code asks "4G, 5G or 2G?", says "Ihar" is not a circle, and greets back. The server needs the new code.
  - The reranker model folder is missing on the server, so every question logs `reranker_failed` and the documents are searched less precisely. Copy `data/models/ms-marco-MiniLM-L-6-v2/` to the server. The log line now names the missing file.
  - When the server was busy, answers ran out of time: 75 seconds and then "AI model is not responding" for a question that took 3 seconds when asked alone. Besides other testers, one cause was ours: after each message, the chatbot writes one-line summaries of the user's older chats with the AI model, outside the answer queue. Users with more older chats caused more of these. Now every AI call waits in one queue, and summaries step aside while a question is being answered.
- **Node type and vendor questions now get answers.** The intent step used to stop "Show eNodeB in BR" and "Show Nokia eNodeB in BR" as "filtering not built yet". Now:
  - A node type question goes to that node type's own report (eNodeB, gNodeB, BTS, SRAN, ghost nodes). On the local NETIQ: 3,842 eNodeBs and 178 gNodeBs in BR.
  - A vendor is sent to NETIQ only for reports where NETIQ really applies it. The check script now tests this by asking each report for a vendor that does not exist: no records back means the filter works. It writes the answer into the report setup (`vendor_filter`).
  - Where NETIQ ignores the vendor, the chatbot says so ("NETIQ can't filter 'MW / UBR - Node Inventory' by vendor yet") instead of showing every vendor as if filtered. Two vendors at once, or two node types at once, get a plain "ask for one" reply.
  - The intent step's AI call still has 15 seconds, but waiting for its turn with the AI model no longer counts. On a busy server it no longer stops early and falls back to word rules.
  - With the AI model off, the test set now passes 324 of 730 (was 305). One older test expected vendor questions to be stopped by the intent step; it now expects the plain vendor reply.
- **Works together with Khushi's speed changes ("Optimized").** Her changes and ours touch the same AI calls. Both are kept: all AI calls share one queue, and chat summaries wait while someone is waiting for an answer. Her retry for empty "thinking" answers and her 5-minute pause after a reranker failure stay as she wrote them.
- **Server guide** (`deploy/SERVER_PREREQUISITES.md`, kept on this laptop only): a new step to run the check script on the server before switching on LIVE, and again after every code update, plus the new settings.
- **Still open:**
  - Reports fetched with GET now send their filters (circle, vendor, technology) to NETIQ. Date, ID, "top N" and trend questions are still stopped by the intent step as "filtering not built yet"; they belong to later tasks.
  - For the Java team: the daily change summary's dates, day-on-day changes and date filter are not built yet in NETIQ.

Files: `src/adapters/netiq_http/client.py`, `src/adapters/netiq_http/response_adapters.py`, `src/security/authentication.py`, `app/orchestrator/chat_service.py`, new `scripts/verify_live_apis.py`, report setups in `configs/reports/`, `configs/allowed_apis.yaml`, `.env.example`, `deploy/SERVER_PREREQUISITES.md`, `tests/conftest.py`, `app/orchestrator/planner.py`, `src/security/sql_guard.py`, `src/security/circle_access.py`, `app/orchestrator/intent_understanding.py`, `app/agents/intent_classifier.py`, `app/agents/semantic_classifier.py`, `configs/models.yaml`, `src/settings/env.py`, `ui/streamlit/config.py`, `src/adapters/llm/provider.py`, `src/schemas/metadata.py`, `src/session/chat_summary.py`, `src/session/result_store.py`, `src/api/routes/conversations.py`, `src/api/routes/export.py`, `src/tools/export/excel.py`, `configs/limits.yaml`, `scripts/generate_report_metadata.py`, `app/knowledge/retrieval/reranker.py`, `app/knowledge/retrieval/retrieval_pipeline.py`, `tests/datasets/orchestrator_testset.jsonl`, `data/benchmarks/netiq_questions_dataset.json`, new `data/fixtures/ai_daily_change_summary.json`. New tests: `tests/unit/test_netiq_live_request.py`, `test_netiq_live_reply.py`, `test_verify_live_apis.py`, `test_circle_codes.py`, `tests/workflow/test_node_type_and_vendor_questions.py`, `tests/workflow/test_conversation_turns.py`, `tests/workflow/test_netiq_export.py`, `tests/workflow/test_api_first_routing.py`; updated: `tests/workflow/test_orchestrator_testset.py`, `tests/workflow/test_report_choice.py`, `tests/workflow/test_conversation_api.py`, `tests/unit/test_semantic_classifier.py`, `tests/unit/test_session_memory.py`, `tests/integration/test_chat_nlu_integration.py`, `tests/workflow/test_report_call_errors.py`, `tests/security/test_live_gate.py`, `tests/benchmark/test_netiq_benchmark_dataset.py`.

## SQL Agent: Safety Check and Read-Only Run (row 5.5)

Before any SQL from the SQL Agent can run, a safety check reads the query and refuses anything unsafe. Safe queries run on Oracle read-only, with a time limit and a row limit. Live SQL stays off by default (`LIVE_SQL_EXECUTION_ENABLED=false`).

- **What the safety check refuses:**
  - Anything but one SELECT: no INSERT, UPDATE, DELETE or DROP, no two queries in one, no `FOR UPDATE` (it locks rows), no `SELECT ... INTO`.
  - Package calls such as `DBMS_LOCK.SLEEP` or `UTL_HTTP.REQUEST`, and functions Oracle does not ship (a home-made function can change data). Normal functions such as COUNT, NVL, TO_CHAR, TRUNC and UPPER are fine.
  - Tables, columns or database links (`table@otherdb`) that are not on the approved list. A table in another schema (`SYS.RAN_CELLS`) is refused too, unless the list names it with that schema.
  - A query without a row limit, or with a limit above 1,000 rows. The limit is read from the query itself (`FETCH FIRST n ROWS ONLY` or `ROWNUM <= n`), so the word "FETCH" inside a value no longer counts, and a PERCENT limit is refused.
  - For a user who sees only some circles: a query with no filter on their own circles, a circle filter hidden inside an OR, any circle outside their login (Karnataka was not caught before), and in a join, a table without its own circle filter. Subqueries need their own circle filter too: before, a query filtered on Bihar could still read all of India through a query inside it, such as "the largest cell name". Admins and all-circle users need no circle filter.
  - A query with no user: without one, the circles can't be checked.
- **`ROWNUM <= n` now works.** It was refused as an unknown column before.
- **The read-only run** (`src/adapters/oracle/read_only.py`): it checks the query first. Only when live SQL is switched on, it connects as the read-only user and starts a read-only transaction. That does not stop `DROP` or `TRUNCATE`, so it also checks the account and runs nothing if it owns a table or has any write privilege (create the user with `deploy/oracle_read_only_user.sql`). Each call to the database may take at most 30 seconds, and at most the row limit is read. The connection is always closed and nothing is ever committed.
- **Every query goes in the audit log** (`logs/audit.log`): who asked, the SQL, how long it took, and whether it ran (with rows), was refused (with the reason), failed, or was not run because live SQL is off.
- **A plain reply for the user** when a query didn't run (`blocked_reply`): "outside your circles (BR)", "I didn't run it", "switched off for now", "took too long" or "couldn't get the data right now". No SQL or database error codes are shown; the details stay in the audit log.
- **The `oracledb` package is added** (version 26.2.0, no Oracle client software needed). Long text columns come back as plain text.
- **Settings:**
  - `configs/sql_allowlist.yaml`: the approved tables and columns. It holds made-up placeholder tables until the approved table list (row 5.3) arrives.
  - `configs/limits.yaml`, `sql:`: the row cap (1,000) and the time limit (30 seconds).
  - New `.env` settings `ORACLE_USER`, `ORACLE_PASSWORD` and `ORACLE_DSN` for the read-only Oracle user (row 5.4). The password is never logged or shown.
- **Still open:**
  - Put the approved table list (row 5.3) in `configs/sql_allowlist.yaml`.
  - Test with the real read-only user (row 5.4).
  - The SQL Agent itself (writing SQL from a question) is not connected to this yet.
- **Server:** the server has no internet, so `oracledb` and the packages it needs (`cryptography`, `cffi`, `pycparser`) are in the offline install bundle as Linux files for Python 3.12. Install them there with `pip install --no-index --find-links=<bundle folder> oracledb==26.2.0`.
- **Tests:** 38 safety-check tests and 13 read-only run tests, with a stand-in connection, so no database is needed.

Files: `src/security/sql_guard.py`, `src/adapters/oracle/read_only.py`, `src/adapters/oracle/connection.py`, `src/settings/env.py`, `requirements.txt`, `constraints.txt`, new `configs/sql_allowlist.yaml`, `configs/limits.yaml`, `.env.example`, new `tests/security/test_sql_guard_rules.py`, new `tests/unit/test_oracle_read_only.py`.

## Chat Fixes From Server Testing (15 Dec)

What we changed after the first tests on the server with live NETIQ data:

- **"RAN, MW/UBR, or both?"** Nodes, boards, IPs and sites exist in both RAN and MW/UBR. A question that names neither, such as "what is the count of total nodes" or "show boards", used to answer with RAN only. Now the chatbot asks: *"Do you want 'RAN - Node Inventory', 'MW / UBR - Node Inventory', or both?"*
  - Reply **RAN** or **MW**: that report opens.
  - Reply **both**: each count and the total, for example "'RAN - Node Inventory': 1,200 records. 'MW / UBR - Node Inventory': 300 records. Total: 1,500 records." (made-up numbers) Then name one of them to see its records.
  - If the login covers several circles, it asks for the circle next and still gives both counts.
  - A question that names a domain ("ran nodes", "mw nodes in bihar", "4G cells") is not asked again.
  - If only one of the two can be fetched (in LIVE mode, the other has not passed the live check yet), it opens that one without asking.
  - If neither can be fetched yet, it says so straight away instead of asking (server test: it asked about boards, then refused MW/UBR because that report has not passed the live check).
- **"How many types of boards?"** The chatbot can't count the different types yet. It now says so plainly and shows the board records, instead of giving the record count as if it were the number of types.
- **Everyday wording now finds the right report:**
  - "duplicate ip" opens the RAN Duplicate IP Audit (it opened an MW report before).
  - "bad rsl", "poor rsl" and "weak rsl" open MW Degraded RSL Links.
  - "which cells are missing lac", "cells without earfcn", "sites without gps": a word in the middle or "without" no longer breaks the match.
  - "mplane", "cplane" and "uplane" without the hyphen are understood.
  - "5G sites with missing gateway IP" now opens the IPs Missing Gateway report instead of the full IP list.
- **Report words alone get the report.** Without the AI model, "orphan txn links", "nms servers" or "links with no traffic" got a definition from the documents. Now they get the report. Questions about meaning ("what is a ghost node", "ghost node detection logic", "ghost nodes kya hote hai") still go to the documents.
- **"count only" after a filter** ("show 4g cells" → "only nokia" → "count only") gives the count of the filtered rows. Before, it said it could not understand.
- **Tests:** 48 new tests. Some older tests expected RAN when no domain was named; they now name RAN, and the questions without a domain moved to the new tests.

Files: `app/llms/report_selector.py`, `app/orchestrator/chat_service.py`, new `tests/workflow/test_domain_choice.py`, new `tests/workflow/test_server_questions_15dec.py`, and updated `tests/unit/test_report_selector_catalog.py`, `tests/workflow/test_dashboard_reports.py`, `tests/workflow/test_realistic_questions.py`, `tests/workflow/test_report_choice.py`.

## Typos in Network Words and "Did You Mean...?" (15 Dec)

From server testing: "what is the count of enoeb report" got "I can't do counts across several reports", although the user meant eNodeB.

- **Typos in report words are fixed.** The spelling fixer could only fix typos into a short word list, and 68 of the 95 words in our report names were missing from it (eNodeB, gNodeB, EARFCN, nomenclature, transceiver...). It now learns every report-name word from the report list by itself, so new reports are covered too. "enoeb" becomes eNodeB, "gnodb" gNodeB, "hardwre" hardware, "cabinate" cabinet. Hinglish words and place names (kitne, dikhao, patna) are left alone.
- **When the chatbot is not sure, it asks.** A word it doesn't know that is close to report words gets: *'The word "enob" is new to me. Did you mean 'RAN - eNodeB'?'* With several options it lists them.
  - Reply **yes** or **haan** (when there is one option), the report name, or **first / second**: that report opens, and the original question still counts ("There are N records in RAN - eNodeB").
  - This works with and without the AI model. When the model asks something general ("Which data would you like?"), the more specific "did you mean" question wins.
- **The wrong message is gone.** "I can't do counts across several reports" now appears only when several reports really match. A count of something no report has gets: "I couldn't find a NETIQ report for this question...".
- **Tests:** 16 new tests in `tests/workflow/test_typos_did_you_mean.py`.

Files: `app/orchestrator/query_normalizer.py`, `app/orchestrator/chat_service.py`, `app/agents/intent_classifier.py`, new `tests/workflow/test_typos_did_you_mean.py`.

## Chat Fixes From Server Testing (16 Dec)

Testers on the server found five problems. What we changed:

- **"Are there any sites without GPS?"** went to the AI model's own question ("GPS coordinates or GPS accuracy?") instead of the report. Questions like "are there any...", "is there any..." and "do we have any..." now count as asking for records, so a clear report question goes straight to its report even when the model wants to ask something.
- **"yes" to an either/or question** got the welcome message. A bare "yes" to "Do you mean A or B?" now gets "Please tell me which one you mean", followed by the same question. A "yes" when nothing was asked gets "What would you like to see?" instead of an answer from the help documents.
- **"only Nokia" showed no records**, although the records were Nokia's. NETIQ's 4G and 5G cell reports match the vendor letter for letter, and in our local NETIQ copy the RAN nodes behind the cells hold no vendor at all, so any vendor gives nothing. The live check (`scripts/verify_live_apis.py`) used to mark a report's vendor filter as working when a made-up vendor gave no rows. Now a real vendor must also give rows. When the shown records hold no vendor at all, the chat says it can't filter them by vendor, instead of "0 matching records".
- **The daily network change summary showed a row of zeros** as if it were real data. When every number in a summary is 0, the chat now says NETIQ has no data for it yet.
- **Karnataka gave no records.** This is NETIQ's data, not the chat: Karnataka is sent with NETIQ's own code (KK), and NETIQ holds no Karnataka records. Nothing changed.
- **"Which cells are missing LAC?"** picked the wrong report on the server. The current code picks "RAN - Cells Missing LAC", so the server needs the latest files.
- **"Does NETIQ replace NMS, EMS or OSS?"** got the AI model's "Are you asking whether... Please clarify." A plain question about NETIQ itself, one that asks for no records, now goes to the NETIQ documents, which have the answer. Without the model, a long question like this got "I could not reliably understand"; it now goes to the documents too.
- The live check also runs on Python 3.12 now: it used a file-reading option that only exists from Python 3.13.
- **NETIQ's five smart shortcuts** on its home screen now work in the chat:
  - "Critical anomalies impacting 10+ sites" asks "RAN, MW, or both?". It shows two new reports: **RAN - Audit Insights** and **MW - Audit Insights**, NETIQ's top audit issues and how many records each one hits. They use the same NETIQ calls as the RAN and MW dashboards. "Both" shows the two lists in one table with a Domain column, not a sum.
  - "Find duplicate Node IDs in network" (and "show duplicate nodes") asks "RAN, MW, or both?" too, like sites and nodes do. "Both" gives each count and the total. Before, it quietly picked the MW report, even for "ran duplicate nodes".
  - "Show sites missing GPS coordinates" now opens the GPS Audit. "List cells missing EARFCN" and "Show ghost or legacy nodes" already worked. NETIQ has these three for RAN only, so they don't ask.
  - The question is asked only when both reports are switched on. If only one is, the chat opens that one; if neither, it says so.
  - The playful "Smart Filter" ideas ("a node that won't leave" and the like) are left out on purpose: they are too vague to point at one report.
- **"Which cells are missing LAC?"** said the report "isn't switched on" on the server. The live check had found that NETIQ holds no cells missing LAC, so it couldn't check the report and left it off. Two changes:
  - The answer now says that LAC is a 2G value, so NETIQ lists only 2G cells, and that 4G and 5G cells use TAC instead ("cells missing TAC"). A report can now carry a sentence like this in its catalog entry (`answer_says`), and the chat says it in the answer itself, not only in the sources panel.
  - The live check now also switches on a report when, checked for every circle, NETIQ itself says it has nothing: 0 records, or a summary of only zeros. "None" is then true for every user, whatever NETIQ does with the circle. Such a report gets `checked_empty: true` in its file. If NETIQ later sends records for it, the chat doesn't show them, because nobody has checked yet that NETIQ applies the circle or that the columns are right. It says "NETIQ now has records in it, but they haven't been checked yet" and asks for the live check to be run again, which then checks it fully and clears the mark. The same goes for every report that was off only because NETIQ had nothing in it.
- **With the AI model on, "ghost nodes" went to the help documents** and got no answer. When the model sends a question to the documents but the question plainly names a report, the report now answers. Questions about meaning ("What is a ghost node?") still go to the documents.
- **Five reports went to the wrong NETIQ address**, so NETIQ answered with an error and the live check kept them off. UBR Transmission Link Audit, MW Planned vs Configured and MW Link Audit were sent to NETIQ's TXN audit address, which serves only the TXN audits. Cell-to-RU Link Audit and RAN Upgrade & Location were sent to the node report address, which doesn't know them. Each now calls the address NETIQ serves it on, and NETIQ answers all five (checked on the local NETIQ, which holds no records for them). The live check on the server switches them on.
- **RAN IP Inventory and the Missing Remarks audit fail only on the local NETIQ**: its database is older than its NETIQ build and lacks a column NETIQ reads. On the server, RAN IP Inventory gave records all day (16 Dec logs). Nothing changed for these.
- **Four fixes to the tester-feedback changes** (the nine items in "NETIQ AI Chat boat Issue and Feedback"):
  - "Column wise count of RAN site report" listed the column names instead of counting them. A column-wise count now counts.
  - "How many circles have ghost nodes present" got "NETIQ defines 23 geographic circles". That answer is now kept for questions that ask only how many circles NETIQ has.
  - Every question for the help documents was sent the last 8 messages of the chat, even a new question, while the screen said no history was sent. Now a question gets the chat history only when it is a follow-up, by the same rule the chat uses everywhere else.
  - With the AI model on, a short follow-up such as "about tool" got the welcome message, because the model took it for small talk. Now only a real greeting, a thank-you or "what can you do" gets the welcome; other short follow-ups are answered from the documents.
- **The live check on the server failed four MW / UBR reports for columns they do have.** NETIQ leaves an empty field out of a row, and the check read just one row, so an empty Hardware Version looked like a missing column. The check now reads 20 rows and counts a column as sent when any of them has it. Separately, MW / UBR IP Inventory read its subnet mask from a field called `subnet`; NETIQ calls it `subnetMask`, so the column was always blank. It now reads `subnetMask`.
- **"How many circles are present in NETIQ" gave only the number, and "name them" then got "I couldn't find an answer"**, because the NETIQ documents don't list the circles. The answer now names all 23 circles from NETIQ's own circle list, such as "Bihar (BR)". Right after it, "name them", "list them" or "which are they" gives the list again, and "list the circles in NETIQ" or "what are the circles in NETIQ" gets the same list. "List them" after a report and "list circles with ghost nodes" are not answered with the list.

Tests: 55 new chat and live-check tests in `tests/workflow/test_server_questions_16dec.py` and `tests/unit/test_verify_live_apis.py`, 12 more in `tests/workflow/test_server_questions_16dec.py` for the four fixes above, 6 in `tests/unit/test_report_addresses.py`, and 2 more live-check tests (a column sent in a later row, the subnet mask field) (no report may send a non-TXN code to the TXN audit address; the five reports call the right address and read the reply's total where NETIQ puts it). The check that no two reports send NETIQ the same request now also looks at which part of the reply each report reads, since each Audit Insights report shares one call with its dashboard. One older test now asks "show mw duplicate nodes", because "show duplicate nodes" asks RAN, MW or both. 11 more in `tests/workflow/test_server_questions_16dec.py` for the circle names, and the four circle-count tests now check that the answer names every circle.

Files: `app/orchestrator/chat_service.py`, `app/agents/intent_classifier.py`, `app/llms/report_selector.py`, `scripts/verify_live_apis.py`, `src/adapters/netiq_http/response_adapters.py` (a NETIQ reply that is one object of name and count becomes one row per name), `src/adapters/netiq_http/client.py` (records from a `checked_empty` report are not shown), the new `configs/reports/ran/ran_audit_insights.yaml` and `configs/reports/mw/mw_audit_insights.yaml` with their entries in `configs/reports/catalog.yaml`, and their test data in `data/fixtures/`. For the five addresses: their report YAMLs in `configs/reports/mw/` and `configs/reports/ai/`, their lines in `configs/reports/catalog.yaml`, and one sentence in `configs/business_rules.yaml`.

## Chat Fixes From Server Testing (17 Dec)

- **"Now give for only bihar circle" after the eNodeB count got "I couldn't find an answer in the NETIQ documents".** The chat still had the eNodeB report in mind, but it didn't see the question as a follow-up. Its quick check for "a new circle for the last report" knew only a few lead-in words ("and", "now", "also", "show", "for"), so "give" and "only" made it give up. The AI model then sent the question to the help documents. Now:
  - The quick check also allows "give", "give me", "get", "only", "just", "sirf", "bas" and "data" / "report" at the end, so "now give for bihar", "just bihar", "bihar only", "sirf bihar" and "now give me for bihar circle data" ask NETIQ for the last report in that circle. It still needs nothing but a circle to be left once these words are removed, so "give me ghost nodes in bihar" is a new question.
  - "Only bihar" and "show only bihar circle" used to search just the rows on screen for the word "bihar" and found 0. A circle is a filter NETIQ applies itself, so these now ask NETIQ again, like "only Nokia" does for reports NETIQ can filter by vendor. A circle outside the user's login is still refused.
  - The AI model's instructions now include a circle follow-up example ("Now give it for only Bihar circle"), not only a vendor one, for wordings the quick check doesn't know.

Tests: 12 new in `tests/workflow/test_conversation_turns.py`: ten wordings that must ask NETIQ for the last report in Bihar, one that a new report with a circle stays a new question, and one that "only MH" is refused when the login doesn't cover MH.

Files: `app/agents/intent_classifier.py`, `app/orchestrator/chat_service.py`, `app/llms/prompts.py`.

## Report Names and Columns From NETIQ's Own Sources (17 Dec)

We compared the chatbot's report files with NETIQ's API list, its column mapping, its RAN data description and its code. Two kinds of gaps were fixed:

- **NETIQ's own report names now reach the report.** NETIQ's screens shorten words ("TXN Node Validator", "Non-Matched Freq. HOP", "Non-Matched Channel BW. HOP", "Orphan Tnx Links"), so the chat now reads "validator" as "validation", "freq" as "frequency", "bw" as "bandwidth" and "tnx" as "txn". Names that differ from ours were added to their reports: "Transmission Node Report", "Missing Remarks Report", "Missing Field Detector", "IP Address Validator", "TXN Non Matched Hop" and "TXN Orphan Nodes". "Orphan Nodes" alone still means the RAN ghost nodes. Three names are used by more than one report in NETIQ itself, so they are left to ask which one: "Port Report" (MW, FTTH and Wireline), "Transmission Link Reports" (three MW link reports) and "Cell to RU Link Audit" (an audit and an AI report).
- **15 report files now list the columns NETIQ sends (160 columns).** A column was added only when NETIQ's reply has the field and NETIQ's screen or its RAN data description lists it:
  - Not added after all: the frequency band and bandwidth fields on the five node reports (all nodes, eNodeB, gNodeB, BTS, SRAN). They are in NETIQ's newer code, but the local NETIQ sent none of them. A listed column NETIQ doesn't send fails the live check, and `--write` would then switch the node report off. The chat still shows them if a NETIQ sends them.
  - 5G Cells gained the frequency band, and RAN IP Inventory gained MAC address, connected port, RAN port speed and connected board.
  - 13 RAN audits had no column list, so the chat showed whatever NETIQ sent. They now list NETIQ's columns with its headers, for example "Attribute" for `duplicateReason` and "Count" for `duplicateCount` in the duplicate audits.
  - The chat still shows every field NETIQ sends. The lists let "column names of X" and column-wise counts use NETIQ's names, and let the live check confirm that NETIQ sends each column.
  - Left out on purpose: columns only in NETIQ's export file and not on its screen (the MW planned-versus-configured views, MW port MAC addresses), the three MW TXN audits (NETIQ builds their reply from views our code copy doesn't show), and the daily network change summary (its column mapping describes the detail table, but the chat calls the summary).

Before switching anything on: run the live check on the server **without `--write` first**. If NETIQ's newer build no longer sends one of these columns, that report shows FAIL with the column's name. Remove that column from its file before running with `--write`, or the report is switched off.

Tests: 35 in the new `tests/workflow/test_report_names_and_columns.py`: the 12 names, "Orphan Nodes" still being ghost nodes, "identify missing fields" in a Wireline VLAN question keeping its report, no band fields on the node reports, one column per audit, and "column names of RAN eNodeB" listing what NETIQ sends.

Files: `app/llms/report_selector.py` and 15 report files: `configs/reports/ran/` (Cell 5G, IP inventory) and `configs/reports/audit/` (13 audits).

## Counting Records Where a Column Has a Value (17 Dec)

The chat can now answer questions about one column's value, with NETIQ's exact total:

- "How many 4G cells in Bihar where TAC ID is 41201?"
- "eNodeBs in Bihar with site id 12345", "nodes where node name contains PAT", "cells where admin status is not LOCKED", "cells with EARFCN DL above 1000"
- "Count of site id column of the eNodeB report in Bihar": the records that have a value in that column.
- Dates: "nodes created after 1 Dec 2025", "since 2025-12-01", "before 01/12/2025" (day first), "between 1 Nov 2025 and 30 Nov 2025", "in November", "in the last 7 days", "today", "yesterday", "where last updated date is 5 Dec 2025". "Created" and "added" mean the created date; "updated", "modified" and "changed" mean the last updated date. A date without a year means the last such day.
- Two or more conditions: "4G cells in Bihar where TAC ID is 41201 and admin status is LOCKED", "eNodeBs created after 1 Dec 2025 and without site id". "And" or a comma starts the next condition. NETIQ applies them all together (checked on the local NETIQ: "site id empty and node id has a value" gave 14 eNodeBs, not 18,572). If the report can't apply one of them, the chat says which and gives no total.
- Empty values: "eNodeBs in Bihar without site id", "with no site id", "where site id is empty / blank / not filled", and the opposite, "where site id is not empty / filled". NETIQ counts "NA", "N/A", "null" and "-" as empty too.

How it works:

- The chat finds the column, the comparison (is, is not, contains, more than, less than) and the value. It sends them to NETIQ as NETIQ's own column filter, the one NETIQ's screen uses. NETIQ filters all its records and sends the total, so the count is never taken from the rows on screen.
- The condition's words no longer choose the report or a circle. "EARFCN DL" is not the Delhi circle, and "freq band" no longer sends an eNodeB question to the MW frequency report.
- "Next page" and a follow-up on the same report ("now for Delhi") keep the condition.
- NETIQ matches text letter for letter, capitals included. When nothing matches a text value, the chat says so.
- NETIQ's "after a date" starts at the beginning of that day, so "after 1 Dec" is sent as "from 2 Dec", and the answer says "on or after 2 Dec 2025". "Between" includes both days.
- A date the chat can't read ("31 Feb 2025") is refused with an example. A word on a date column ("where created date is abc") is never sent: NETIQ fails (HTTP 500) on it.
- NETIQ's own missing-value reports keep their questions: "hardware with no serial number" still goes to the missing serial number report, and "nodes without name" to the nodes missing name report. Only a question that doesn't pick one of these reports becomes an "is empty" condition.

Safety: NETIQ ignores a column it doesn't know, without saying so, and then sends the total of every record. So:

- Each report lists the columns NETIQ's filter reads (`column_filters` in its file, taken from NETIQ's code). This starts with 8 reports: 2G, 4G and 5G cells and the five node reports (all nodes, eNodeB, gNodeB, BTS, SRAN). Their created date and last updated date are marked `data_type: TIMESTAMP`, NETIQ's own type for them.
- A report uses its list only after the live check proves that NETIQ applies every column on it:
  - once per column, a value no record has (1900-01-01): NETIQ must send no rows;
  - "is empty" plus "has a value" on one column must add up to the report's total;
  - per date column, after 2100, before 1900 and between two days of 1900 must each send no rows.

  With `--write` this sets `column_filter: true` in the report's file. Until then, the chat says "I can't filter X by Y yet" and gives no total.
- A column the report doesn't have: the chat says so and gives no total. Before, "4G cells in Bihar where PCI is 100" gave the total of all 4G cells.
- Not yet: circle-wise or column-wise counts with a condition (the chat says it can't).

Checked on the local NETIQ (17 Dec, without `--write`): all five node reports pass every part of the check. For example, 14 eNodeBs have no Site ID and 18,558 have one: 18,572 in all. The 2G, 4G and 5G cell reports have no local data, so only the server can check them.

To switch it on, on the server:

1. Run `python -m scripts.verify_live_apis --ids RAN_ENODEB RAN_NODE_INVENTORY RAN_GNODEB RAN_BTS RAN_SRAN RAN_CELL_2G RAN_CELL_4G RAN_CELL_5G` without `--write`. Each report shows "column filters work" or "column filters IGNORED: <what NETIQ didn't apply>".
2. If a column is ignored, remove it from that report's `column_filters` list. If "IS_EMPTY/IS_NOT_EMPTY" or a date range is named, that NETIQ build doesn't know the operator: send the line to me before going on.
3. Run it again with `--write`, then restart the backend.

Tests: 45 in the new `tests/workflow/test_column_conditions.py` (reading the condition, plain questions that have none, the request NETIQ gets, exact totals from the sample data, the refusals, "next page" and "now for Delhi" keeping the condition, the live check) and 52 in `tests/workflow/test_column_dates_and_empty.py` (every date and empty-value wording, the from/to dates NETIQ gets, totals from the sample data, the refused dates, the missing-value reports keeping their questions, and the live check's empty and date tests), and 13 in `tests/workflow/test_two_column_conditions.py` (finding each condition, the rest of the question, both sent to NETIQ, one bad condition refusing the question). The 730 test-bank questions give the same results with and without this change (449 pass both ways).

Files: `app/llms/column_conditions.py` (new), `app/orchestrator/chat_service.py`, `src/schemas/reports.py`, `src/adapters/netiq_http/client.py`, `app/llms/report_selector.py` (the missing-value reports), `scripts/verify_live_apis.py`, 8 report files in `configs/reports/ran/` (cell 2G, 4G, 5G, node inventory, eNodeB, gNodeB, BTS, SRAN), `data/fixtures/ran_cell_4g.json`, and the test files above.

## Questions No NETIQ Report Answers (17 Dec)

We ran the NETIQ team's stitching questionnaire (55 questions) through the chat. Many of its questions ask for a check that no NETIQ report gives, like which hops can be upgraded, free ports, hops sharing a channel nearby, or the sites that depend on one hop. Before, the chat found a report by one word ("hop", "node") and showed its whole list as if it were the answer. Now:

- A question asking for one of these checks gets "I understood the question, but I can't do ... yet" and no records: upgrade checks, free slot and port checks, nearby channel checks, high-low frequency checks, path checks (alternate or mapped path), "which have X and which do not", RSL change in dBm, incomplete records, and filtering by band ("band 1800").
- A hop ID ("hop BR-HOP-1001") is read as a link ID, so the chat says it can't look up one hop instead of showing every hop. "hop 1+0" is a hop type, not an ID.
- "last 15days" (no space) is read as a date range.
- Comparisons the chat can't do yet ("more than 4 dependent sites") get a plain reply instead of an internal technical message.
- NETIQ's own report where one fits: "hops on low capacity w.r.t planned" goes to MW Planned vs Configured; "cells where no Erfcn is defined" goes to Cells Missing EARFCN ("Erfcn" is a common misspelling); settings mismatched between a hop's A and Z ends asks which of NETIQ's three Non-Matched hop reports you want (frequency, hop type, channel bandwidth), and naming one kind goes straight to its report.
- "Are there duplicate node IDs...?" and "Which hops...?" count as asking for records.

Files: `app/orchestrator/chat_service.py`, `app/orchestrator/entities.py`, `app/llms/report_selector.py`, `app/llms/column_conditions.py`. New tests: `tests/workflow/test_stitching_questionnaire.py` (27 tests). The 730 test-bank questions: 456 pass (449 before), and none that passed before fails.

## Every NETIQ Read Report Switched On (18 Dec)

On the server, many reports answered "it isn't switched on in the assistant", because only reports that passed the live check could be shown. Now:

- A user who may see every circle (PAN India) gets every NETIQ read report, checked or not, including NETIQ's Excel download.
- A user limited to some circles still gets only reports that passed the live check, because an unchecked report may not limit its records to their circles. They are told so in plain words.
- NETIQ APIs that change data stay blocked, whatever is switched on.
- "MW site report" now shows NETIQ's MW / UBR Site Inventory, with a note that the count includes UBR sites, instead of refusing.

Files: `src/adapters/netiq_http/allowed_api.py`, `src/adapters/netiq_http/client.py`, `app/orchestrator/chat_service.py`, `configs/reports/catalog.yaml`. Tests: `tests/security/test_live_gate.py` (rewritten), updated `tests/security/test_write_api_block.py`, `tests/workflow/test_domain_choice.py`, `tests/workflow/test_report_call_errors.py`, `tests/workflow/test_user_feedback_regressions.py`, `tests/unit/test_report_feedback_fixes.py`.

**Live check: board and transceiver reports.** NETIQ leaves empty fields out of its MW / UBR Board Hardware and Transceiver replies. On the server, a few columns were empty in all 20 sample rows, so the live check counted them as missing and failed both reports before checking the circle. These two reports are now marked `skips_empty_fields: true`. For them, a column that is empty in every sample row counts as blank, not missing, and the circle and vendor checks still run. If none of the expected columns come back, the report still fails.

**Clearer reason for 3 MW reports.** For MW Configuration Validation, All Validation and MIDS Validation, the chat used to say NETIQ's API "is not on the assistant's allowed list". That was out of date: the API is on the list. It now says the assistant's setup for the report is not finished. They can be switched on once we have the request NETIQ's own screen sends for each one. Files: `app/orchestrator/planner.py`, `tests/unit/test_shared_report_codes.py`, `tests/datasets/orchestrator_testset.jsonl` (notes only).

**SQL tests use NETIQ's real tables.** Prince's SQL schema mapping (18 Dec) replaced the made-up tables in the SQL safety list with NETIQ's real tables, so 8 tests that still asked for the old ones were refused. They now use real tables: 4G cells from `CELL4G_DATA`, MW node IPs from `NODE_MW_DATA`, hop capacity from `VW_MW_TR_LINK_REPORT` and MW audit categories from `VW_MW_NODE_AUDIT_REPORT`. Files: `tests/unit/test_oracle_read_only.py`, `data/benchmarks/netiq_questions_dataset.json`.

**Circle questions in any wording (with Khushi's change).** Khushi's change answers "how many circles" in any wording with NETIQ's circle list, such as "total circles?" or "kitne circles hai netiq me". Two kinds of question now skip that list again: a question about the user's own circles ("how many circles are available to me", "which circles can I see"), and one that names a circle by its code, like the follow-up "now give me the count of AS circle", which gives the AS count for the report just shown. Files: `app/orchestrator/chat_service.py`. Tests: `tests/workflow/test_server_questions_16dec.py`.

**FTTH and Wireline reports and circles.** NETIQ keeps FTTH and Wireline data under its own fixed circles, not under state circles. The live check showed that a circle filter on these reports, and on AI Daily Change Trend, is ignored. Three changes follow from this:
- A general word such as "link", "port" or "hardware" no longer picks an FTTH or Wireline report unless the question names FTTH or Wireline. "share br link report" now asks: MW or UBR transmission links?
- The live check now records whether NETIQ applies the circle (`circle_filter`). The 11 reports where it doesn't are marked `false`.
- On those reports, a question with a circle gets a plain answer: NETIQ doesn't split that report by circle. Every circle's records are never shown as one circle's.

Files: `app/llms/report_selector.py`, `scripts/verify_live_apis.py`, `app/orchestrator/chat_service.py`, the 11 report YAMLs. Tests: `tests/workflow/test_fixed_circle_reports.py`.

**More server questions answered (18 Dec).** On the server the AI model often took longer than 15 seconds, so the keyword rules answered instead. These fixes cover the questions they got wrong:
- **No more "I could not reliably understand".** Before, 75 of the 730 test-bank questions got this reply when the model was busy. Now a question that asks for no records goes to the documents, for example "netiq mein login nahi ho raha". A data question with no matching report gets the plain "no NETIQ report" answer.
- **Stitching works.** Our setup of the stitching report used the wrong request, total and circle column; all three are fixed. NETIQ's own filters are now used: the status, the technology (2G/4G/5G) and one site ID, which NETIQ searches in the RAN, A-end and Z-end site.
  - "which sites in Bihar are unstitched" shows the services with status Unresolved, and the answer says so.
  - "stitching status HR" and "Haryana ka stitching kitna complete hua" show NETIQ's stitching summary (stitched, partial and unresolved counts).
  - Other conditions NETIQ's stitching filter takes also go to NETIQ: plane ("4G user-plane path"), confidence ("confidence < 80%", which becomes 79 or less), the status in any wording ("where status is unresolved", "stitching errors") and "where site id is X". The answer names each one.
  - A condition NETIQ can't apply gets a plain answer listing what it can filter, never rows that ignore the condition. Examples: "where the N3 endpoint is missing", "where the stitching VLAN differs from raw", "stitching issues".
- **Baseline mismatch.** "punjab cell baseline not match list" now uses NETIQ's own Deviated Cells view (new report AI - Baseline Deviated Cells). Before, it showed every baseline record.
- **Link or node failure impact.** "if the link WB0011-WB0020 fails, which sites are hit?" now gets a plain answer: NETIQ can't work this out. It points to what NETIQ does have, which is the dependent sites of a node and a site's topology. Before, it showed an unrelated site list.
- **Audit result.** "Gujarat RAN ka latest audit result" now shows NETIQ's RAN audit insights, instead of asking which of 3 audits.
- **Read-only.** "clear the stitching cache", "refresh the dashboard data", "retrain the AI engine" and similar requests get the read-only answer.
- "There are 1 records" now reads "There is 1 record".
- **Counting records in a report.** "how many records are there in FTTH report" was refused with "I can't do counts
  across several reports". Several FTTH reports fit, so now the chat asks which one (Node, Port or Link Inventory)
  and then gives that report's total. The same goes for wireline and "how many cells in Bihar" (2G, 4G or 5G).
- **RAN and MW together.** "how many nodes across RAN and MW in Bihar" counted only RAN. Now it gives both totals
  and their sum, like answering "both".
- **Circle names the AI model writes oddly.** The model sometimes wrote "Bihar (BR)", "Bihar Circle" or broken text
  as a circle, and the chat then asked which circle was meant. These now read as Bihar. A "circle" the user never
  typed is ignored. A name the user did type and NETIQ doesn't know is still asked about.

The test bank's expectations were updated for these questions (31 cases), and the business rules for stitching were updated to match. The test bank now passes 482 of 730 without the AI model (448 before).

Files: `app/orchestrator/chat_service.py`, `app/orchestrator/planner.py`, `app/llms/report_selector.py`, `src/adapters/netiq_http/client.py`, `configs/reports/ai/stitching_end_to_end_service_report.yaml`, `configs/reports/ai/ai_baseline_deviated.yaml` (new), `configs/reports/catalog.yaml`, `configs/business_rules.yaml`, `tests/datasets/orchestrator_testset.jsonl`. Tests: `tests/workflow/test_server_questions_18dec.py`, plus 5 older tests updated.

Live check files: `scripts/verify_live_apis.py`, `src/schemas/metadata.py`, `configs/reports/mw/mw_ubr_board_hardware.yaml`, `configs/reports/mw/mw_ubr_transceiver.yaml`. Tests: `tests/unit/test_verify_live_apis.py`.

## SQL Agent Answers From NETIQ's Live Database (18 Dec)

- **Only the live database.** The SQL Agent now does all 10 steps of its design. It writes the query, checks it, adds
  the user's circles, runs it read-only on NETIQ's Oracle database and says what came back. There is no stand-in
  data. With the live switch off, or if the database is slow or down, nothing runs and the answer says why.
- **The switch.** `LIVE_SQL_EXECUTION_ENABLED=true` in `.env`, with `ORACLE_USER`, `ORACLE_PASSWORD` and
  `ORACLE_DSN`. It is off by default.
- **No condition is dropped.** Before, the agent's quick rules answered "How many 4G cells are on site 42326_DL?" by
  counting every 4G cell. Questions with a site or node ID, a state such as inactive or down, a number comparison or
  a per-site breakdown now go to the SQL model. The quick rules still answer plain counts and vendor-wise lists.
- **The SQL model knows NETIQ's rules.** Skip deleted rows, join on IDs, count distinct sites, compare text
  case-blind, read technology from `SUPPORTED_TECHNOLOGY` and always add the row limit. If the model doesn't answer,
  the agent says so and does not guess a query.
- **One safety check from start to end.** The query, with the user's circles passed as separate values, is checked
  when it is written and checked again just before it runs. It runs in a read-only transaction with a time limit and
  a row cap, and every run is written to the audit log.
- **Every named condition is checked.** After the quick rules write the SQL, the agent checks that each vendor,
  node type, technology, missing TAC or site ID and circle the question names is in it. Before, "4G cells from
  Nokia" counted every 4G cell, because those rows have no vendor column. Such questions now go to the SQL model, and
  the safety check refuses any column or table it makes up. "eNodeBs" and "gNodeBs" (plural) are read too.
- **The SQL model gets what it needs.** It now gets the circle codes ("in Bihar" means BR), what each table holds
  ("every row is one 4G cell") and what a column means (IS_ACTIVE: 1 = active, 0 = inactive; CELL_ADMIN_STATUS:
  LOCKED or UNLOCKED). It also gets the joins a question needs: cells to nodes for a vendor, sites to nodes for a
  technology. A status column is shown only when the question asks about it, so the model doesn't add a filter
  nobody asked for. Sample patterns such as `VENDOR = 'NOKIA'` are no longer labelled "mandatory". So inactive,
  locked and vendor-wise cells, sites with 5G and "nodes with more than 4 boards" now get the right SQL.
- **Two more checks before SQL runs.** An OR without brackets, which would cancel every other condition, goes back
  to the model once for a repair. The circle step no longer returns a circle value the SQL doesn't use, which Oracle
  would refuse.
- **Mock data removed.** The safety-check tests now use NETIQ's real tables. A sample export with made-up rows and an
  example of made-up tables in the docs are gone.
- **MW questions too.** The SQL Agent now knows NETIQ's MW tables: MW nodes, MW links (both ends), MW boards and MW
  IPs, and how they join. It skips deleted rows. "MW links that are down" gets a plain reply: NETIQ keeps MW
  inventory, not live link state. UBR questions still say UBR isn't ready yet.
- **The chat falls back to it.** The chat still asks NETIQ's reports first. When no report can answer a data
  question (a condition, a count or a lookup the reports can't do), or the NETIQ report call fails, the SQL Agent
  reads the answer from NETIQ's database, read only and limited to the user's circles. Business-rule answers,
  blocked calls and questions the chat asks back are never replaced. This works only while
  `LIVE_SQL_EXECUTION_ENABLED=true` and a read-only Oracle user is set in `.env`; otherwise the chat answers as before.
- **NETIQ's tables under another owner.** When the read-only user doesn't own the NETIQ tables, set `ORACLE_SCHEMA`
  in `.env` to NETIQ's schema name, and table names are read from there. Only a plain schema name is accepted.

## Chat Fixes From Server Testing (22 Dec)

- **"Why can't I see all circles?" gets the right answer.** It used to list NETIQ's 23 circles. Now it explains
  that a user's role decides which circles they see, and that an administrator can give more access. "How many
  circles are there?" still lists the circles.
- **A condition is no longer dropped.** "Show MW links with 1024QAM in Bihar" used to show every Bihar MW link,
  because the report can't filter by modulation. The same happened with "inactive", "locked", "active", "up" and
  "down". Now the chat says plainly that the report can't filter by that word, and the SQL Agent answers from NETIQ's
  database when it is switched on. Words a report is about ("degraded RSL links", "duplicate IP") and "list down"
  (meaning "list") still get their report.
- **SQL answers say more clearly what they show.** When the database has more rows than the 100 shown, the answer
  says "The first 100 rows ...; there are more" and the table's total says Unknown (it used to say 100). The answer
  names the circle searched ("Bihar") instead of "all circles", which only described what the user may see.

## Report Retrieval (22 Dec)

- **Users with several circles get all of their circles.** A user who may see, say, Bihar and Gujarat used to be asked
  "Which circle do you want?" Now the chat asks NETIQ for each of their circles one by one and shows the records
  together: "There are 730 records in RAN - Ghost Node in your circles (Bihar, Gujarat)". NETIQ is never asked for
  every circle at once, so no one sees a circle they don't have. "Next page" carries on from one circle into the
  next, and a short reply like "Delhi" then shows just that circle.
- **A question can name several circles.** "How many ghost nodes are there in Bihar and Gujarat" used to say "I can
  show one circle at a time". Now it answers for both: "There are 730 records in RAN - Ghost Node in Bihar and
  Gujarat". A circle the user may not see is still refused. Full circle names ("Gujarat", "Tamil Nadu") are now read
  everywhere, and Hinglish time words ("is week", "pichle mahine", "aaj") are read like "this week", so the chat says
  it can't filter by date yet instead of quietly dropping them. (Since 23 Dec dates do filter: see
  "Dates Without a Column Name".)
- **Only the columns you ask for.** "Show only node id and node name of ghost nodes in Bihar" now shows just those
  two columns instead of all 37. Column names can be written as NETIQ shows them ("Node ID") or in the plural, and
  "next page" keeps the same columns. Words that aren't columns ("only Nokia ghost nodes") still work as before.
- **"Show only ..." with a new report is a new question.** After MW nodes in Maharashtra, "show only node id and node
  name of ghost nodes in Assam" used to search the MW table on screen and find nothing. Now it fetches the ghost nodes.
  "Show only Nokia" still filters the table on screen.
- **The table's page buttons and the NETIQ Excel file keep the question's condition.** Page 2 of "4G cells where cell
  name contains patna" used to come back without the condition. Now it keeps it, and the picked columns too.
- **No data is an empty answer, not an error.** When none of a user's circles has records, the answer says no records
  were found.
- **SQL answers give the result in words.** "Top 5 vendors by MW nodes in PB and HR" used to say "2 rows from NETIQ's
  database (all circles)". Now it says "MW nodes by vendor in Haryana and Punjab: Ceragon 167 and Cambium 1. Only 2
  vendors found." The answer names only the circles the database query really searched. "Top 5" now gets 5 rows
  (it got 1 when the AI model was off), and "Gujarat" or "Tamil Nadu" written in full is no longer missed.
- **The chat now knows the MW and UBR reports guide.** The NETIQ team's guide to the 16 MW and UBR reports (what
  each report is for, what every column means and why it is used) is now in the chat's knowledge base, next to the
  solution document and the user manual. "What does Node Category mean in the MW node report?" now answers "MW for
  microwave or UBR for unlicensed band radio". The file is data/knowledge/NETIQ_MW_UBR_Reports_Guide_Knowledge_Base.md.
  After deploying, rebuild the knowledge index on the server: `python -m scripts.ingest_knowledge --force`.

## Database Safety Fixes (22 Dec)

- **Ordinary questions are no longer refused as "delete" requests.** The new check that refuses "delete all ghost
  nodes" also refused "please clear my doubt about sites", "sites ke baare me doubt clear kar do", "clear chat
  history" and "who can grant me access on Bihar circle?", answering "I never delete, truncate, drop or change
  anything". These now go through as normal questions. Real delete and change requests are still refused, and a pasted
  `GRANT` (for example "grant dba to ...") is now caught too.
- **The script that creates the read-only database login is easier and safer to run**
  (`deploy/oracle_read_only_user.sql`). It asks once for the schema that owns the NETIQ tables (it used to ask once
  for every table, 63 times), hides the password while it is typed, and no longer prints it on the screen. A test
  checks that the script gives read access to exactly the tables the SQL Agent may use, and nothing more.
- **Before deploying:** the SQL Agent now runs nothing when its database login owns a table or can write. If the
  server's login is the one that owns NETIQ's tables, answers from the database will stop with "The database login
  isn't read-only". Ask the database team to run the script, then put the new login in `.env` (`ORACLE_USER`,
  `ORACLE_PASSWORD`) and the owner's name in `ORACLE_SCHEMA`.

## Txn Types and "My Circles" (22 Dec)

- **Txn now has its two types, MW and UBR, like NETIQ's Type switch (ALL / MW / UBR).** Asking for MW used to bring
  MW and UBR together, because most Txn reports in NETIQ filter only by that switch. Now "UBR ports in Delhi" or
  "MW duplicate nodes in Kerala" asks NETIQ for that type only, the same way NETIQ's own screen does, and the answer
  names it: "Here's Txn → UBR - Port Inventory in Delhi". This also works for the Txn dashboard, the next page and
  Excel exports.
- **"Txn" means MW and UBR together.** "Show Txn nodes in Gujarat" now lists all MW and UBR nodes (it used to open
  the Txn dashboard). "MW and UBR nodes" also gets all of them; before, NETIQ could find none. To "RAN or MW / UBR,
  or both?" you can now answer "Txn", "MW" or "UBR".
- **"How many circles do I have access to?" is answered from your login**: "You have access to 3 circles: Haryana,
  Kerala and Punjab." Other wordings work too, such as "what are my circles", "which circles can I see" and "mujhe
  kitne circles ka access hai". "Why can't I see all circles?" still explains that your role decides this, and now
  also names your circles.

## "All Circle" Questions (23 Dec)

- **"For All circle" now means every circle.** After "5G cell count of AS circle", the question "Total count of
  Cabinet report for All circle" answered for Assam again, because only "all circles" was understood. Now "all
  circle", "all the circles", "every circle" and Hinglish "sabhi / saare circles" work too.
- **A login with some circles gets all of its circles.** "Ghost nodes for all circles" used to be refused for such a
  login ("I can't do that kind of filtering"). Now it gets its circles together, for example "in your circles
  (Bihar, Gujarat)".
- **"Cabinet count for all the circles" asks for cabinets**, not for the list of NETIQ's circles.

## Dates Without a Column Name (23 Dec)

- **You no longer have to name the date column.** "How many records are in the Cabinet Report for 20 October 2026?"
  used to count every record. Now the chat uses **Created Date**, or **Last Updated** when you say "updated",
  "changed" or "modified". The answer says which one it used: "where Created Date is on 20 Oct 2026".
- **Normal date wording works**: "20/10/2026", "20 October", "yesterday", "last 7 days", "October 2026", "from 1 to
  20 Oct 2026" and Hinglish "20 October ka data". Day comes before month. Misspelt months are fixed. "Last week" means
  the last 7 days and "last month" the last 30 days, counted back from today.
- **The report is remembered.** After a cabinet report, "Give me all records for 20 Oct 2026" is about cabinets, with
  the same circle. "This date" means the last date you asked for. With no earlier report, the chat asks which one.
- **69 reports can be filtered by date**, on the dates NETIQ itself can filter by. The chat first checks that NETIQ
  really applied the date. If not, it says so and gives no count.
- **A date is never dropped silently.** The chat says so when a report can't be filtered by date (for example the site
  map), when a date doesn't exist (31 Feb), or when two separate dates are asked for. The stitching report can't be
  combined with a date yet.
- **Dates are shown in India time**, as on NETIQ's screen. The table and the Excel files made by the chat used to show
  them 5.5 hours early, sometimes on the day before.
- **Good to know:** for 2G, 4G and 5G cells, RAN IP inventory and audit mapping rules, NETIQ also matches the dates of
  the node or site, so its count can include records created on another day. The answer says this.
- **"MW links with worsening RSL" is no longer answered with a list of all links.** NETIQ's reports hold no signal
  history, so the chat says it can't do trends over time.

## Site and Node IDs in a Question (23 Dec)

- **An ID now works without the word "site".** "MP7788 what change last 30 days" used to ignore MP7788 and show the
  changes of every site, and "cabinets of PB1234" showed every cabinet in Punjab. Now the chat asks NETIQ's own search
  box for that ID, and the answer says so: "where ID or name contains PB1234". NETIQ's own ID forms work too, such as
  "42326_DL", "BSPAT-12_BR" and "MRBTS-123456".
- **"How many 5G cells are present at site 42326_DL?" is answered.** The chat used to say it can't look up one site.
- **It works on 30 reports**, among them RAN nodes, 4G and 5G cells, cabinets and IPs, MW ports, VLANs, IPs and links,
  and network changes. The ID can be combined with a date, and it is kept for the next page and for "RAN or MW?".
  "Now for PB5678" changes only the ID.
- **An ID is never dropped silently.** Where NETIQ can't look an ID up (for example FTTH hardware or wireline nodes),
  the chat says so and shows no list. It also checks once per report that NETIQ really looks the ID up.
- **One ID at a time.** The search finds every ID that contains the text, so "MP7788" also finds "MP77881".
- **For network changes**, NETIQ searches the IDs and names of nodes and cells, not the site ID. The answer says this
  when nothing is found.

## Site IDs on More Reports, Dated Counts per Circle, and Missing Circles (23 Dec)

- **Site IDs now work on MW nodes, RAN and MW boards, core IP and 2G cells.** NETIQ's search box doesn't look at the
  site ID there, so the chat uses NETIQ's Site ID column instead: "MW nodes at site BHDPA-12_BR".
- **MW capacity hops by site or node ID** are answered from NETIQ's link report, which finds a site at either end of a
  link. The answer says so.
- **Circle-wise counts, column-wise counts and comparisons can have a date.** Try "circle wise count of RAN nodes for 20
  Oct 2026" or "compare 4G cells in Delhi and Haryana for 20 Oct 2026". Every circle is counted for that date only.
- **"Show only Nokia ghost nodes in Assam" works as a first question.** It used to ask for an earlier answer. "Show only
  Nokia" alone still filters the last answer.
- **One circle that doesn't answer no longer fails the whole answer.** When several circles are asked together, the chat
  shows the others and names the missing one: "NETIQ didn't answer for Gujarat, so its records are not in this answer."
  "How many are there?" and the Excel file's details page name it too. If no circle answers, or three fail, the chat
  says NETIQ is not answering. A comparison still needs both circles.
- **Two circles named after an answer about one circle** now give those two. "4G cells in Kerala and Assam" right after a
  Bihar answer used to show Bihar.

## Counts, Totals, Top N and Comparisons (23 Dec)

- **Python does the maths, never the AI model.** The chat gets the numbers from NETIQ, adds them up in Python (Pandas),
  and writes the answer from the result.
- **The numbers match NETIQ's screen.** For "vendor wise MW nodes in Gujarat" the chat asks NETIQ for the count of each
  vendor, then checks that the parts add up to NETIQ's own total for the same report. If they don't, it says so and
  gives no number.
- **What you can ask:**
  - Count by a column: "vendor wise MW nodes in Bihar", "RAN nodes by node type", "circle wise count of ghost nodes".
    Hinglish works too: "vendor ke hisaab se".
  - The most, the least or the top few: "which circle has the most RAN nodes?", "top 3 vendors of MW nodes".
  - How many different: "how many different vendors in RAN nodes?"
  - The share: "vendor split of RAN nodes" also shows each part in percent.
  - Average, highest, lowest and sum: "average hop capacity in Bihar". Records without a number are left out, and the
    answer says how many.
  - Top records: "top 5 MW capacity hops in Bihar by max capacity".
  - Side by side: "compare RAN nodes in Bihar and Gujarat", "compare Nokia and Samsung RAN nodes in Maharashtra",
    "compare MW nodes vendor wise in Bihar and Madhya Pradesh". The answer gives the difference too.
- **Follow-ups keep the count.** After "vendor wise MW nodes in Bihar" you can say "now for Madhya Pradesh", "which one has
  the most?", "compare with Gujarat" or "show me the records". Dates, vendors and other conditions still apply.
- **RAN and MW together:** when you choose "both", the two are counted side by side.
- **When the chat gives no number, it says why:** there is no such column, the column has too many different values (for
  example Node ID), or it holds words and not numbers.
- **Good to know:**
  - A column with many different values can only be counted when the list has 1,000 records or fewer. Name a circle or
    add a condition to make it smaller.
  - Counts by day and by month came later: see "Day-wise and Month-wise Counts".
  - The limits are in `configs/limits.yaml` under `aggregation`.

## Fixes from the QA Team's List (23 Dec)

- **Column-wise counts cover the whole report.** "Column wise count of RAN eNodeB" used to count only the rows it had
  read. It now gives, for each column, how many records have a value and how many are empty, over every record. A column
  NETIQ can't count is named instead of getting a wrong number.
- **Column names match NETIQ's screen.** 65 report files gained the columns the screen shows, such as Processed At,
  Freq Band and Bandwidth. "Column names of ..." also looks at one live record: it adds new columns NETIQ sends (for
  example Serving Plane) and leaves out those an older NETIQ doesn't send yet. These columns are marked `optional: true`,
  so a missing one no longer fails the live check.
- **A total for a named report covers all circles.** After a question about Assam, "Total count of Cabinet report" used to
  count only Assam. It now counts every circle and says how to get only Assam. Short follow-ups like "how many are
  there?" still keep the circle.
- **Counts for one date.** "In cabinet report under created date column total count of 20 Oct 2026" and "record count
  after applying Created Date = 20 October 2026" now give the count, not the list of columns.
- **Questions about NETIQ itself.** "What are the disadvantages of NETIQ?" and follow-ups like "about tool" are answered
  from the documents. They no longer repeat the greeting.
- **No condition is dropped silently.** "MW nodes where software version is not empty" used to give the total of all
  nodes. "Software version" now finds the SW Version column, "where vendor is empty" works, and an unknown column gets
  "has no column called ...".
- **More columns can be used as conditions.** For a column the live check hasn't covered, the chat first asks NETIQ for a
  value no record has. If records come back, NETIQ ignores that column, and the chat says so and gives no count.
- **Column filters use NETIQ's own column names.** On the cabinet and board reports the reply says `node_id`, but NETIQ's
  filter only knows `nodeId`. The wrong name was ignored without a warning.

## Filtering an Answer in Plain Words

After a report answer, ask for just the part you want. No AI model is used (`app/orchestrator/result_filter.py`).

| Ask | What you get |
|---|---|
| `only Nokia`, `Nokia or Ericsson only`, `except Huawei` | Rows by vendor or any other column value |
| `only Bihar and Delhi` | Rows of those circles |
| `where vendor is not Nokia`, `node name contains PAT`, `capacity <= 200`, `where vendor is empty` | Rows by a condition |
| `show only node id and vendor`, `hide circle column` | Only those columns |
| `sort by node name desc`, `top 5 by capacity`, `first 10` | Ordered or shortened rows |
| `clear filters` | The full answer again |

- Follow-ups add up until you clear them or ask a new question. The Excel button exports what is shown.
- A new question can say it too: `ghost nodes in Bihar sorted by node name`, `node id and vendor columns of MW node inventory in Bihar`.
- Answers up to `max_retrieval_records` (1,000) are read in full before filtering. For bigger ones the answer says it covers only the records shown; add a circle, date or `where ...` condition so NETIQ filters all of them.
- **Bigger reports, one condition (24 Dec):** `only enodeb` or `where node type is enodeb` after the RAN site report now asks NETIQ again, so all records are filtered and not only the 50 on the screen. This works for the columns NETIQ can filter by. If you hid columns or sorted first, the filter still covers only the records shown, and the answer says so.
- **On the Stitching page and its report (24 Dec):** `only partial`, `only 5G` and `only control plane` are asked of NETIQ too. After a stitching summary, `only 5G` gives the 5G figures.
- `column names` after a report lists its columns, and `next page` works again after `clear filters`.
- Words the filter doesn't fully understand are handled as a normal question.

## Dashboard Figures, Also Circle by Circle (23 Dec)

- **The chat now gives the dashboard figure you ask for.** NETIQ's RAN and Txn dashboards hold about 56 ready-made
  figures. "Total NMS count of RAN dashboard" used to answer "There are 56 records", which is only how many figures there
  are. It now gives the Total NMS figure, with the previous value and the change.
- **The names on NETIQ's cards work:** NMS Discovery, Site Discovery, Node Discovery, Cell Discovery, Transmission Discovery
  and Hardware Discovery. "RAN NMS discovery count of BR circle" shows that card: total, new, updated and deleted NMS.
- **Circle by circle:** "circle wise NMS discovery count of RAN dashboard" gives one row per circle. "Circle wise discovery
  counts on both RAN and TXN dashboards" sets both side by side. The chat asks NETIQ for each circle's own dashboard, and
  says so if NETIQ's figure for all circles is different from their sum.
- **Follow-ups keep the figure:** "now for Gujarat", "circle wise", "for all circles", "same for the Txn dashboard".
- **"For all circles" after an answer for one circle** shows the same report for all circles. It used to list the names of
  NETIQ's circles.
- **Good to know:** NETIQ refreshes its dashboards after each data load, so a figure can differ a little from a report's
  live total. The RAN dashboard can be shown for one vendor ("Nokia NMS count on RAN dashboard"), the Txn dashboard can't.
  A dashboard can't be limited to a date; the chat says so.
- The code is in `app/orchestrator/dashboard.py`.

## All Dashboard Cards and NMS Vendors (23 Dec)

- **The other dashboard cards answer too.** Until now the chat read only the discovery cards. It now also gives:
  - **Audit Insights** (RAN and Txn): "audit insights count on RAN dashboard", "GPS issue count in audit insights".
  - **AI Inference** (RAN): "total count of AI inference sites", "AI predicted cells count".
  - **Network IP Audit** (RAN): "missing VLAN count in 4G network IP audit".
  - **Discovery health:** "NMS discovery health" gives the percentage and the word on the card, for example 75% (Good).
  - **Network Audit Overview** (RAN): total issues, consistent cases, the consistency rate and every issue.
  - **The charts:** node and cell distribution, capacity-wise hops, link configuration, node IP version and vendor-wise nodes.
  - **Changes since the last data load** (RAN): "how many eNodeB changed vs previous on RAN dashboard".
- **Percentages** are given as on the screen: "Correct Sites 300 (75%)".
- **Missing Hardware can be split** as on NETIQ's screen: "missing hardware breakdown" counts the nodes without cabinet info, HW
  version, serial number, board name or product code, and those with no boards. It works for up to six circles at a time.
- **"Not updated" is no longer read as "updated".** "How many NMS are not updated" gives the Not Updated figure.
- **An audit issue asked by its name** ("nomenclature issue count") gives NETIQ's figure. It could get a sample number from the
  documents before.
- **The page names in NETIQ's menu work:** Radio, Transport, Microwave and UBR Intelligence.
- **The names on NETIQ's screen work:** "standalone MW", "standalone UBR", "RAN with Txn", "sites without lat long" and
  "ghost node".
- **Vendors behind Total NMS:** "How many vendors are available in Total NMS on the RAN dashboard?" gives the number of
  vendors, their names and how many NMS each one has. It also works for one circle and for the Txn dashboard.
- **Circle by circle** works for these cards as well. On the Txn dashboard, NETIQ sends only the top five audit issues of each
  circle, so an issue outside a circle's top five is left blank, not shown as 0.
- **A card that only one dashboard has:** "network IP audit count for MW" says that NETIQ shows it on the RAN dashboard only.
- **No dates:** a dashboard shows only its latest figures, and the chat says so when a date is asked.
- **Not yet:** the list of AI-inferred sites. The chat gives their count and points to the NETIQ screen for the list.
- The code that reads the cards is in `src/adapters/netiq_http/dashboard_cards.py`.

## Professional Replies, No Sources Named (23 Dec)

- **The chat introduces itself.** "What is your name?", "Who are you?" or "aapka naam kya hai" now gets a short introduction and
  what the assistant can do, at once. Small typing mistakes ("What is you name") work too. It used to search the documents
  for about 10 seconds and say it couldn't find an answer there.
- **When there is no answer, the reply is simply "I couldn't find an answer to that"** with a tip on what to ask instead. It
  doesn't say where the chat looked, and the "Data Sources & Evidence" box is not shown.
- **The other fixed replies follow the same rule:** they no longer mention documents, the database, an API or the AI model.
- **For support:** the reason is still in the server log and in the reply's status, for example
  `KNOWLEDGE_INDEX_UNAVAILABLE` when the knowledge index has to be built again.

## Column Names, Counts Under a Column, and Tables as on the Screen (24 Dec)

- **Column names of the dashboards' cards.** "Provide the column names available under the Total Cell Name tab in RAN Cell
  Discovery" lists the columns NETIQ shows when a figure on that card is clicked. It works for every discovery card (NMS, site,
  node, cell, transmission, hardware) of the RAN and Txn (MW, UBR) dashboards, and for AI Inference and Network IP Audit.
  - A question for a whole dashboard ("column names of MW dashboard") gives one table with the columns of each card.
  - An audit issue or a chart opens one of NETIQ's reports, so "column names of Missing Hardware on RAN dashboard" gives the
    columns of that report.
  - "What are its column names?" after an answer means the report just shown. "Column names" alone asks which report.
- **A value counted under a named column.** "What is the total count of eNodeB under the Node Type column in the RAN Site
  Report?" counts the eNodeB records of that report. The words can come in any order, also in Hinglish ("status column me kitne
  FAILED hai"), and for any column: vendor, admin status, issues...
  - "RAN site report under the node type column total count of enodeb" was read as a question for column names. Not any more.
  - "eNodeB count of RAN site report" also counts in the RAN site report. It used to open the separate eNodeB report.
  - "Count of empty records in the RAN site report" asks which column should be empty, because NETIQ looks for empty values
    column by column. "Count of empty node type in RAN site report" gives the number. "Empty" was ignored before.
  - NETIQ compares capital letters too. When "locked" finds nothing, the chat looks up how NETIQ writes it (LOCKED) and counts
    that. It never counts a longer value: UNLOCKED is not LOCKED.
  - A column the report doesn't have is said plainly, and nothing is counted.
- **Tables read as on NETIQ's screen.** A report's table now has the screen's column names, in the screen's order: "IP Address,
  IP Description, Subnet Mask..." for the IP Address Validator, not NETIQ's internal field names. The Excel file made from the
  table follows.
  - Fields that NETIQ sends but doesn't show on its screen are left out of the table. "Column names of X" still mentions them
    ("NETIQ also sends ...").
  - The column lists of 25 reports were put in the order of the screen, and the two Txn link audits (missing and orphan links)
    got theirs.
- The columns of the cards are in `configs/dashboard_columns.yaml`; the code is in `app/orchestrator/screen_columns.py`,
  `app/orchestrator/dashboard.py` and `app/llms/column_conditions.py`. Tests: `tests/workflow/test_columns_and_node_type.py`.

## Stitched Services: the Right Number (24 Dec)

- **"How many stitched services in Gujarat" counted everything.** The word "stitched" was not read as a status. It is now, so a
  list ("stitched services in Punjab") has only the services with status Stitched.
- **The number comes from the stitching summary.** The stitching report has one record for each hop of a path, so its total is
  not a number of services. The summary counts sites: "120 of 200 sites are Stitched (60%)". A site with at least one stitched
  service counts as Stitched, and the answer says so when services were asked.
  - It also answers percentages, "stitched vs unstitched", several circles side by side, and "circle wise stitched sites" (a row
    for every circle).
  - A count for 4G or 5G only, or for one plane, also comes from NETIQ's own numbers (see the next section).
- **Nothing is dropped silently.** "What about Kerala" after a stitched question keeps the status. A list of two statuses at once
  is refused in words, because NETIQ shows one status at a time.
- **The circle column of the stitching report** is read under the name NETIQ sends (`circleCode`). The report failed its check on
  the server because of it.

## The Whole Stitching Page in the Chat (24 Dec)

Every number on NETIQ's Stitching page can now be asked in the chat, in plain English or Hinglish.

| On the page | Ask, for example |
|---|---|
| Top cards (total, stitched, partial, unresolved, confidence, errors) | "stitching summary of Gujarat", "how is stitching in Odisha" |
| Map view details (RAN, transport and core nodes, links, circuits) | "how many Microwave links in stitching in Punjab" |
| Technology chart (4GU, 4GC, 5GU, 5GC, 2G) | "technology wise stitching in Assam", "4G vs 5G stitching" |
| NOC insight | "NOC insight for stitching in Kerala" |
| AI inferred status, Suggested | "how many suggested sites in Delhi" |
| Circles | "which circle has the highest stitching", "which circles have no stitching data" |
| Link types and confidence ranges | "link type wise stitching", "confidence ranges in stitching" |
| The page's lists | "VLAN mismatch", "edge routing discrepancy", "unassigned service node identifiers", "low confidence services" |
| One site | "why is site AB1234 not stitched" gives its status and NETIQ's remark |

- **The report's filters:** status, plane, technology, confidence ("below 80"), one site, circle, link type and the report's
  own columns. A condition NETIQ can't apply is refused in words, never ignored.
- **Follow-ups keep the subject:** "and partial?", "only 5G", "what about Assam".
- **What the numbers count is said.** The summary counts sites by their best status. The report has one record for each hop.
  Partial, Suggested and Unresolved services are counted only at sites that have no better one: this is how NETIQ counts them.
- **What NETIQ doesn't have is said:** no history or trend, and no average number of hops.
- **How stitching works:** the chat now gives all five steps of the logic, and the right score range for each status. A short
  summary of the steps was added to section 9.10 of the Solution Document's knowledge file, so
  **run `python -m scripts.ingest_knowledge --force` after deploying.**
- **Columns as on NETIQ's screen, for all reports.** Every report was compared with NETIQ's screen: names, capital letters and
  order. The stitching report has the same 36 columns. The Network Health reports, which had no list of their own, now have one.
- **New reports used** (read only): `STITCHING_CIRCLE_STATS`, `STITCHING_TECH_PLANE`, `STITCHING_LINK_TYPES` and
  `STITCHING_CONFIDENCE`. Until the live check passes on the server, users limited to some circles can't open them:
  `python -m scripts.verify_live_apis --write --ids STITCHING_END_TO_END_SERVICE_REPORT STITCHING_SUMMARY STITCHING_CIRCLE_STATS
  STITCHING_TECH_PLANE STITCHING_LINK_TYPES STITCHING_CONFIDENCE`
- The code is in `app/orchestrator/stitching_page.py`. Tests: `tests/workflow/test_stitching_page.py`.

## Cell-to-RU Audits and the AI Insights Engine's Lists (24 Dec)

NETIQ has two reports called "Cell-to-RU Link Audit", and it counts sites in two places. The word "AI" in the question now
decides which one the chat opens.

| The question | What opens on NETIQ |
|---|---|
| "Cell to RU link audit", "missing cell to RU count" | Network Health Scorecard, Mapping, Cell-to-RU Link Audit |
| "AI cell to RU link audit", "suggested RU for cells" | AI Insights Engine, Cell-to-RU Link Audit |
| "count of AI inferred sites", "AI predicted cells count" | the figure in the dashboard's AI Inference box |
| "show me the AI inferred sites" | the records behind that figure |
| "total count of site inference", "total nodes in AI inference" | AI Insights Engine, the Site, Node or Cell Inference list |
| "duplicate nodes" | the duplicate node audits |
| "AI duplicate nodes", "AI duplicate cells" | AI Insights Engine, Duplicates |

- **Follow-ups work too:** "and the AI one?", "without AI", "and total sites?". They keep the circle.
- **Five lists are newly connected** (read only): Site, Node and Cell Inference, AI Duplicate Node IDs and AI Duplicate Cell
  Names. Before, the chat said that NETIQ has no API for them. The other lists of the Duplicates tab (removed nodes and cells,
  exceptions, recommendations) are not connected yet.
- **A condition on these lists is no longer dropped:** "site inference where remark is empty" used to show every record.
- **A status counted in the stitching report** ("in the stitching reports, total count of unresolved") is the report's own total.
- **After deploying,** run the live check. Until it passes, users limited to some circles can't open these lists:
  `python -m scripts.verify_live_apis --write --ids AI_SITE_INFERENCE AI_NODE_INFERENCE AI_CELL_INFERENCE AI_DUPLICATE_NODE_IDS
  AI_DUPLICATE_CELL_NAMES AUDIT_CELL_RU_MAPPING AI_CELL_TO_RU_LINK_AUDIT`
- The rules are in `app/llms/report_selector.py` and `app/orchestrator/dashboard.py`. Tests:
  `tests/workflow/test_cell_to_ru_and_inference.py`.

## No Word of the Question Is Dropped by the SQL Agent (26 Dec)

This matters only where live SQL is switched on (`LIVE_SQL_EXECUTION_ENABLED=true`), as it is on the server.

- **The problem.** When no NETIQ report fits, the SQL Agent can answer. Its fast path (fixed rules, no AI model) ignored words
  it did not know. "Show me the degraded microwave links in Punjab" listed every link and looked like a correct answer.
- **The fix.** The fast path now answers only when it knows every word of the question. Any other question goes to the AI model.
  The list of known words is `_RULES_READ` in `app/agents/sql_agent.py`.
- **The AI model's SQL is checked too.** "How many Ceragon MW nodes in Punjab" went to the model, and its SQL counted every
  vendor. SQL that leaves out a word of the question, or adds a vendor nobody asked for, is no longer used: the user sees
  NETIQ's own answer. The check is `_model_left_out`. It compares words, not meaning, so a right word on a wrong column still
  passes. If a good question is refused, add its everyday word to `_RULES_READ`.
- **A filter that can never be true** ("status is empty AND status is not DELETE") made every count 0. The model now gets one
  chance to correct it.
- **Short replies keep their question.** "MW" as the answer to "RAN or MW?" was sent to the SQL Agent on its own, so it listed every
  MW node. A follow-up is no longer sent there; the user sees NETIQ's own answer.
- **Several vendors:** "How many Nokia and Ericsson RAN nodes in Punjab" gives a number for each. It counted only Nokia before.
- **Degraded, congested, overloaded, faulty, unhealthy, unstable, weak:** no column marks a record this way, so the SQL Agent
  refuses them. The AI model had made up a condition for "degraded".
- **"Degraded microwave links"** now opens NETIQ's own report, "MW - Degraded RSL Links".
- **Until this code is on the server,** set `LIVE_SQL_EXECUTION_ENABLED=false` there, or the old answers can still appear.
- Tests: `tests/unit/test_sql_agent_run.py`, `tests/workflow/test_sql_fallback.py` and
  `tests/workflow/test_dropped_conditions.py`.

## Short Follow-up Questions Lose No Word (28 Dec)

- **Circle codes inside other words.** After a stitching answer, "and errors for Odisha" left the topic, because Odisha's code "OR" was
  cut out of "errors". The same happened with "map" (Andhra Pradesh, "AP") and with "plane" and "one" (North East, "NE"). Circle
  names and codes are now taken out as whole words only: `_without_circles` in `app/orchestrator/chat_service.py`.
- **"And errors?"** after a stitching number showed the normal summary. It now gives the number of services with a stitching error.
  "Partial and errors" gives both numbers.
- Tests: `tests/workflow/test_stitching_page.py` and `tests/workflow/test_cell_to_ru_and_inference.py`.

## Day-wise and Month-wise Counts (28 Dec)

- **Ask:** "month wise RAN nodes in Bihar", "day wise RAN nodes in October 2026", "which month has the most RAN nodes",
  "har mahine kitne RAN nodes bane". The table has every day or month in order, also those with no records.
- **Which date:** the created date (some reports call it Insert Date). When the question says "updated", the last updated date.
- **Which period:** the one in the question. Without one, the last 30 days or the last 12 months, and the answer says so.
- **Each record counts once.** NETIQ's own filter for one day also takes a record of exactly 00:00:00 the next day, so adding up
  the days would count it twice. The chat asks how many records are before each date and takes the difference.
- **Follow-ups work:** "now for Gujarat", "day wise", "vendor wise". Two circles or two vendors can stand side by side.
- **When it gives no number, it says why:** the report has no date column, the period is too long (one circle: up to 59 days or
  months), or RAN and MW are asked together.
- **Good to know:** NETIQ keeps today's inventory, not its history. These are records by their date, not how the total changed.
- Files: `app/orchestrator/aggregation.py`, `app/orchestrator/chat_service.py`, `src/tools/data_extraction/aggregation.py`.
  Tests: `tests/workflow/test_day_month_counts.py`.

## Fixes from the QA Team's List and the Server Check (28 Dec)

- **Changed sites and nodes.** "Total count of update site in RAN", "how many sites were removed" and "and removed sites?" give the
  Updated, New or Removed figure or list. Before, they gave the total of all sites.
- **Four site reports gave every site:** Standalone Sites, Standalone RAN Sites, Standalone Sites without GPS and RAN Matched Sites.
  Their setup sent NETIQ the wrong type. Each gives its own number now.
- **A vendor or circle inside a report's name:** "standalone Nokia sites in Bihar", "new Nokia sites".
- **Vendors of a dashboard:** "how many vendors are on the RAN dashboard" counts the vendors of its Total NMS, so ZTE is not missed.
- **MW, UBR and ALL in one question:** "Txn node report count of MW, UBR and ALL" gives the three numbers together.
- **A site, node or cell ID in the audit reports:** "is node MRBTS-938394 present in the IP Validation report?" is looked up in NETIQ.
  This works in 19 audit and MW reports (`search_finds` in their files).
- **"Txn site report"** opens the MW / UBR site report. Before, it opened the Orphan RAN Site Audit.
- **Column names** are read from 50 of NETIQ's records, not one, because NETIQ may leave out a field that is empty in a record.
- **MW / UBR Port Inventory** no longer fails the live check when NETIQ doesn't send Manufacturer.
- **After deploying,** new report files are marked as not checked, so run the live check for them again and restart the backend.
  Compare the four site reports with NETIQ's Txn dashboard before switching them on (add `--write`):
  `python -m scripts.verify_live_apis --ids DASH_STANDALONE_SITES DASH_STANDALONE_RAN_SITES DASH_STANDALONE_SITES_NO_GPS
  DASH_RAN_MATCHED_SITES`
- **Still to check on the server:** the IDs in the audit reports that are empty on our local NETIQ, the column names of the RAN IP
  report, and month-wise counts of cells.
- Tests: `tests/workflow/test_qa_feedback_28dec.py`, `tests/workflow/test_change_words.py`,
  `tests/workflow/test_dashboard_tiles_batch4.py`, `tests/unit/test_verify_live_apis.py`.

## Service Stitching in the Knowledge Base (29 Dec)

- **What it does:** the chat explains the whole stitching logic of NETIQ's document of 21 December 2026: the five steps, how the parent
  node, the hops, L2 / L3 and the Core are found, MAC and VLAN rules, link names, circuit labels, the 19 error categories, the audit
  flags, the AI audit with its four conditions, the points of the confidence score, the report columns, the KPIs and every term.
- **One file:** `data/knowledge/NETIQ_Service_Stitching_Knowledge_Base.md`. The older stitching rules were taken out of the Solution
  Document's file, because they said other things (for example that the management plane is ignored).
- **Complete answers:** a question for steps, a list or points gets every step or item as a numbered list. Other answers stay short.
- **Explanation or numbers:** "NO_TX_NODE cause", "which core node is used for 5G control plane" and "stitching ke saare steps batao" are
  explained. "How many sites are stitched in Gujarat" and "unstitched sites in Punjab" still give NETIQ's numbers and lists.
- **Cleaner answers:** lists keep their lines, and remarks such as "Reason: the evidence states" are left out, in all explanations.
- **Column names:** "Stitching report columns" gives the names of the columns, no longer the records. Other reports too.
- **Quicker index update:** `python -m scripts.ingest_knowledge` adds only the new passages and removes the old ones.
- **"Stitched till L2" has a score of 30 to 79** (it is a Partial or a Suggested service). The chat had said 70 to 79, because the
  passage it read gave no score. "What score does stitched till L2 have" now goes to the document; "how many sites are stitched till L2" still
  gives the number of sites.
- **After deploying:** run `python -m scripts.ingest_knowledge` once (without `--force`) and restart the backend.
- **To confirm with the NETIQ team:** the document gives two values for a few points, such as the FTTH port (1/1 or 0/2), the port order from
  MW to Wireline, and the points an L2 to AGW cloud loses (30, or 10 by the points table).
- Files: `app/orchestrator/stitching_page.py` (`asks_logic`), `app/orchestrator/chat_service.py`, `app/llms/knowledge_agent.py`,
  `app/knowledge/vector_store.py`, `app/knowledge/retrieval/retrieval_pipeline.py`, `configs/knowledge.yaml`, `configs/models.yaml`.
- Tests: `tests/unit/test_stitching_knowledge.py`, `tests/unit/test_hybrid_retrieval.py`.

## Stitching Errors and Paths from the Database (29 Dec)

- **What it does:** the chat answers stitching questions that no NETIQ report covers: the error category and its remark, "stitched till L2",
  last mile, PCM path, available path, last verified site and node, the AGW or L2 POP of one site, and the suggested path.
- **Examples:** "error category wise count of unstitched sites in Bihar", "services with NO_TX_NODE in Bihar", "suggested path for site
  BHAOU-02_BR", "how many sites are stitched till L2 in Gujarat", "stitching error report of Punjab".
- **Where it reads:** NETIQ's table `STITCHING_LINEAR_DATA`, read only and only the user's circles. One row is one RAN node of a site in one
  technology, so sites are counted once each. Fixed rules write the SQL, so these answers don't wait for the AI model. Only a condition the
  rules can't read (for example a vendor) goes to the model.
- **When it can't be read,** the chat says so and gives no number. Before, a report answered and left the condition out.
- **Meanings stay with the documents:** "what is PCM path" and "match basis kya hai" are explained.
- **Corrected column names:** `STITCHING_DATA` has `L2CIRCUIT`, `L3CIRCUIT`, `L2SITE_ID` and `L3SITE_ID`, and `V_STITCHING_REPORT` has no `ID`,
  as on the server.
- **4G and 5G no longer mix:** after "4G nodes in Bihar", the question "5G nodes in Bihar" got the saved SQL of the first one. The saved SQL
  is now kept separately for each condition.
- **Needed on the server:** the database login of the chat needs read access to `STITCHING_LINEAR_DATA` (`deploy/oracle_read_only_user.sql` has
  the line), `ORACLE_SCHEMA` must name the owner whose table has all 39 columns, and `LIVE_SQL_EXECUTION_ENABLED` must be on.
- **Not checked yet on the real table:** the exact values of the plane and last mile columns.
- Files: `app/sql/stitching.py`, `app/sql/planner.py`, `app/sql/readiness_and_selector.py`, `app/sql/plan_cache.py`,
  `app/agents/sql_agent.py`, `app/orchestrator/chat_service.py`, `configs/sql_allowlist.yaml`, `configs/knowledge.yaml`,
  `docs/data-model/for-sql-agent/data_model.json`, `docs/data-model/team-mapping/schema_map.json`, `deploy/oracle_read_only_user.sql`.
- Tests: `tests/unit/test_stitching_database.py`, `tests/workflow/test_stitching_database_chat.py`,
  `tests/unit/test_sql_agent_optimization.py`.

## NETIQ's Decommission Ledger in the Chat (29 Dec)

- **What it does:** the chat now shows the lists of NETIQ's "Decommission Ledger" screen: everything that was deleted from the network and is
  kept as history. Before, "decommissioned RAN site inventory report" showed every RAN site.
- **Nine lists:** RAN NMS, sites, nodes, cells and hardware; MW and UBR NMS, sites, nodes and hardware.
- **Examples:** "decommissioned RAN sites in Mumbai", "deleted MW nodes in the last 7 days", "how many 5G cells were decommissioned in Bihar",
  "decommissioned eNodeBs in Punjab", "is RAN site BR0456 decommissioned".
- **Which words open it:** "decommissioned", "deleted" and "retired". "Removed" still means the dashboard's list of what is gone since the last data
  import, and so does "deleted" when the question says "dashboard". A question that names neither RAN nor MW/UBR is asked back.
- **Dates:** "in the last 7 days" goes by the Update Date, the same date NETIQ's own date range uses on that screen.
- **Filters:** circle, vendor, technology, dates, a site or node ID, and conditions on a column.
- **A request to do it is refused:** "decommission site BR0456" gets the read-only answer. "Decommission site report" is a list.
- **Still closed:** the frequency sync and the DB console of NETIQ. The first changes NETIQ's data, the second runs any SQL on its database.
- **Not in these lists:** links and cabinets. For links the chat points to "removed MW links".
- **After deploying:** users limited to some circles get these lists only after the live check:
  `python -m scripts.verify_live_apis --write --ids LEDGER_RAN_NMS LEDGER_RAN_SITES LEDGER_RAN_NODES LEDGER_RAN_CELLS LEDGER_RAN_HARDWARE
  LEDGER_TXN_NMS LEDGER_TXN_SITES LEDGER_TXN_NODES LEDGER_TXN_HARDWARE`, then a restart. The vendor filter also waits for this check.
- Files: `configs/reports/ledger/`, `configs/reports/catalog.yaml`, `app/llms/report_selector.py`, `app/orchestrator/dashboard.py`,
  `app/orchestrator/chat_service.py`, `src/adapters/netiq_http/client.py`, `src/security/destructive_guard.py`, `configs/allowed_apis.yaml`.
- Tests: `tests/workflow/test_decommission_ledger.py`.

## The Excel File Has Every Record, for Every Report (29 Dec)

- **The problem:** the Excel file often held only the 50 records on the screen. NETIQ's complete file was used only for some reports, only up to
  5,000 records and only for one circle. All RAN sites (112,075), audit reports, dashboard lists and answers for several circles got 50 rows.
- **Now:** the chat first asks NETIQ for its own complete file. When NETIQ has none for the answer, or can't send it, the chat reads all pages
  from NETIQ, with the same circle, filters and conditions as the answer, and writes the file itself.
- **Up to 150,000 records in one file.** For more, the chat says so at once and asks for one circle or vendor.
- **Never silently incomplete:** if NETIQ stops answering midway, the file keeps what came, and its name says so, for example
  `RAN_SITE_INVENTORY_98000_of_112075.xlsx`.
- **Time:** a big file can take several minutes, because NETIQ sends it piece by piece. The screen now waits up to 16 minutes for a file
  (`NETIQ_AI_EXPORT_TIMEOUT`). At most three calls go to NETIQ at the same time for one file.
- The limits are in `configs/limits.yaml` under `export`.
- Files: `src/api/routes/export.py`, `src/tools/export/excel.py`, `src/tools/data_extraction/retrieval.py`,
  `src/adapters/netiq_http/client.py`, `configs/limits.yaml`, `ui/streamlit/api_client.py`, `ui/streamlit/config.py`.
- Tests: `tests/workflow/test_export_every_record.py`, `tests/workflow/test_netiq_export.py`.

## Which Circles, Vendors and Node Types Have Data (29 Dec)

- **The problem:** "How many circle data present in netiq" ended in "an internal error". The AI model that reads the question had sent back an empty
  circle name, and the code stopped at it. This could happen with any question.
- **Fixed for every question:** empty values from the model are left out, and a reading that breaks a rule now counts as no reading, so the chat goes
  on with its own rules.
- **Also wrong:** the question went to the documents, which don't have the answer, and the database part read "how many vendors" as "how many nodes".
- **Now:** such a question goes to the database at once, to NETIQ's node table. No AI model is needed, so the answer is fast.
- **Only the names:** "Data is present for 11 circles: Assam, Bihar, Gujarat, …". There is no table, no number of records, and no word about where the
  data was read. "Next page" or "only Bihar" after it goes on with the report shown before, not with the count behind this answer.
- **Examples:** "how many circle data are present", "which circles have data", "how many vendors are present in netiq", "list all vendors",
  "which vendors are in MW", "how many vendors in Bihar", "how many node types are present".
- **RAN or MW:** a question that names neither is answered from the RAN nodes. "MW" in the question gets the microwave nodes. MW and UBR nodes
  are in one table, so the query now keeps to the node category MW, as NETIQ's screens do. UBR questions are counted from NETIQ's node report.
- **Deleted nodes are not counted**, the same rule as in NETIQ's reports.
- **"How many circles are there in NETIQ"** still gets the list of all 23 circles NETIQ knows.
- **When the database can't be read,** NETIQ's node report counts them instead, only slower.
- **Rights:** a user sees only their own circles, as everywhere.
- Files: `app/sql/distinct_values.py`, `app/sql/planner.py`, `app/sql/readiness_and_selector.py`, `app/agents/sql_agent.py`,
  `app/orchestrator/chat_service.py`, `app/orchestrator/intent_understanding.py`, `src/schemas/intent.py`.
- Tests: `tests/workflow/test_values_present.py`, `tests/unit/test_intent_understanding.py`.

## Five Questions from the QA Team (29 Dec)

- **Two vendors in one question:** "show Nokia and Ericsson 4G nodes in Delhi" used to ask for one of them. NETIQ's filter takes one vendor, so the
  chat now asks NETIQ for each vendor and joins the answers. It says how many records each vendor has ("Nokia 70, Ericsson 3"), the table has a
  Vendor column, and the next page and the Excel file hold both. Two vendors with two circles work too.
- **Where two vendors still don't work, the chat says so:** on the dashboards, whose percentages can't be added up, and in reports that NETIQ doesn't
  filter by vendor.
- **Leaving a vendor out:** "4G nodes without Nokia" showed only Nokia, the opposite. The chat now says it can't leave a vendor out of a report.
  "MW nodes except Nokia in Bihar" keeps Bihar (it had left Bihar out as well).
- **"Is this node ID in the IP Validation report?"** The chat looks the ID up with NETIQ's own search. A question with an ID now looks in every circle
  the user may see. Before, it kept the circle of the question before it, so an ID of another circle was "not found".
- **"How many reports are in Validation of RAN in the Network Health Scorecard?"** The chat now knows NETIQ's menu: it gives the number and the names
  of the reports in any part of the Network Health Scorecard, the Network Truth Repository, the AI Insights Engine and the Decommission Ledger.
  The menu is in `configs/report_menu.yaml`: when NETIQ's menu changes, change it there and restart the API. NETIQ hides reports a login has no
  right to, so a user's own menu can be shorter.
- **A card asked of the wrong dashboard:** "user plane count of Network IP Audit of the MW dashboard" used to say where to ask. NETIQ has this card on
  the RAN dashboard only, so the chat says that and gives the RAN figures at once. "User plan" is read as "user plane".
- **"Total cell only of AI Inference"** can mean NETIQ's "Cell Only" tile or the total of the cells, so the answer has both figures.
- Files: `src/tools/data_extraction/retrieval.py`, `src/schemas/reports.py`, `src/api/routes/export.py`, `app/orchestrator/chat_service.py`,
  `app/orchestrator/dashboard.py`, `app/orchestrator/report_menu.py`, `app/orchestrator/result_filter.py`, `configs/report_menu.yaml`, `configs/slang.yaml`.
- Tests: `tests/workflow/test_two_vendors.py`, `tests/unit/test_report_menu.py`, `tests/workflow/test_dashboard_kpis.py`,
  `tests/workflow/test_id_in_question.py`.

## Filters in Any Wording, and Precision / Recall of the Document Search (30 Dec)

- **The problem:** "give me RAN cell 2g report for BTS ID - BSC-414836/BCF-664" gave all 258,312 cells. A filter was read only after words such as
  "where" or "with" and before "is" or "=". In any other wording it was left out, and nothing said so.
- **Now:** the name of a column next to a value is a filter, whatever words or signs are around them: "BTS ID - X", "for BTS ID X", "LAC=1837",
  "X as BTS ID", "jiska BTS ID X hai", "TAC ID above 41200", "admin status LOCKED". There is no list of sentences to keep up: the names come from the
  report files, so the columns of a new report work as well.
- **Several filters:** "LAC 1837 and RAC 204" and "LAC - 1837, RAC - 204" use both.
- **Never the whole report instead:** when a value has no column ("2g cells for BSC-414836/BCF-664"), when the report has no such column ("PCI 100"),
  or for two values of one column ("LAC 1837 or 1838"), the chat says what it needs.
- **"At least" and "at most":** NETIQ compares only with "more than" and "less than", so the chat says how to ask.
- **Text values** without a sign need capitals, a digit or quotes: 'cell name "patna"', "cell name: patna". Else "show cell name report" would be a filter.
- **Precision@k and Recall@k** are now in `scripts/eval_retrieval.py`, next to Hit@k and MRR, for k = 1, 3 and 5. They measure the document search
  only. Precision: how many of the first k passages are right. Recall: how many of the right sections are found.
  Run `python -m scripts.eval_retrieval --limit 100` with Ollama on.
- **Stitching services by technology:** an answer about 4G or 5G services no longer ends with "and 0 Abis", because Abis belongs to 2G only.
- Files: `app/llms/column_conditions.py`, `app/orchestrator/chat_service.py`, `app/orchestrator/stitching_page.py`, `scripts/eval_retrieval.py`.
- Tests: `tests/workflow/test_free_conditions.py`, `tests/unit/test_retrieval_measures.py`.

## Lists Asked in Plain Words (31 Dec)

- **The problem:** "MW node with no links" opened the right list, but "how many MW nodes in Bihar don't have MW links" showed all the links instead.
- **Now:** the same thing in everyday words opens NETIQ's own list: "nodes that don't have any link", "nodes jinka link nahi hai", "sites without
  coordinates", "cells jinme TAC nahi hai", "IPs used by more than one node", "links whose frequency is not as per plan".
- **No sentence list to keep up:** the lists are read from the report names, so a new "X Missing Y" report works as well. Other words for the same thing
  (coordinates for GPS, sector for cell) are in `configs/slang.yaml`, under `same_thing`.
- **No such list in NETIQ:** for "sites that don't have boards" the chat says so. It never shows every site instead.
- **MW and UBR nodes with no link:** the report asked NETIQ for the wrong node type and got 0 records. It now asks for MW and UBR nodes.
- Files: `app/orchestrator/plain_conditions.py`, `app/orchestrator/chat_service.py`, `app/llms/report_selector.py`, `configs/slang.yaml`,
  `configs/reports/catalog.yaml`, `configs/reports/health/nh_nodes_no_link.yaml`.
- Tests: `tests/workflow/test_plain_conditions.py`.

## SQL Agent: Two More Questions, Its Own Log, and the Server's Login (31 Dec)

- **Sites with both MW and UBR links:** "which sites in Bihar have both MW and UBR links" is answered now. Before, the SQL Agent looked at one table
  where the answer needs two.
- **Vendor of stitched sites:** "vendor wise count of sites stitched till L2 in Bihar" takes the vendor from the site's RAN node. Sites whose vendor isn't
  known are left out, and the answer says so.
- **Circles with stitching data:** the table of stitching errors and paths holds only some circles. For a circle without data the chat says it isn't
  available yet and names the circles that have it, instead of answering 0. The circles are read from the table, so a new one needs no change here.
- **`logs/sql_queries.log`:** for each question that reached the SQL Agent, the SQL it wrote, how many rows came back, how long the SQL took and how long the
  full answer took. A failed or refused query is there too, with the reason.
- **The server's database login:** the chat runs no query with a login that could change data. Two tables that the server's login owns
  (`API_DETAIL_DATA`, `TEMP_ROUTEINFO_DATA`) are accepted now, next to the 6 rights accepted earlier the same day. Any other table or right still stops every
  query. The chat itself can neither read nor change those two tables.
- Files: `app/agents/sql_agent.py`, `app/sql/both_types.py`, `app/sql/stitching.py`, `app/sql/planner.py`, `app/sql/readiness_and_selector.py`,
  `src/observability/sql_log.py`, `src/adapters/oracle/read_only.py`, `src/schemas/sql_registry.py`, `configs/logging.yaml`, `configs/sql_domains/ran.yaml`.
- Tests: `tests/unit/test_sql_two_tables.py`, `tests/unit/test_stitching_circles.py`, `tests/unit/test_stitching_database.py`,
  `tests/workflow/test_sql_query_log.py`, `tests/security/test_destructive_guard.py`.
