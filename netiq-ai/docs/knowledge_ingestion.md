# Offline NETIQ document ingestion and retrieval

## Approved source boundary

The vector pipeline reads **only** the markdown files listed under `models.knowledge_index.documents` in `configs/models.yaml`: `NETIQ_Solution_Document_Knowledge_Base.md` and `NETIQ_User_Manual_Knowledge_Base.md` (the knowledge-base versions of the NETIQ Solution Document and User Manual), `NETIQ_MW_UBR_Reports_Guide_Knowledge_Base.md` (the MW / UBR reports) and `NETIQ_Service_Stitching_Knowledge_Base.md` (the whole service stitching logic of 21 December 2026). The stitching rules are kept in that one file only, so an old rule can't be found next to a new one. It does not crawl the rest of `data/knowledge`, `knowledge_base/`, or other folders. All factual knowledge answers are retrieved from this markdown-backed index; the legacy fixed-Q&A JSON matcher has been removed. Each chunk records its source filename, section number and title, section path, chunk number, document title, and relative source path. Markdown has no pages, so no page number is stored and answers cite the section (for example `§9.10.6.4`).

## Architecture

1. `app/knowledge/markdown_sections.py` reads each `.md` file and opens a new section at every numbered heading (and every top-level heading); unnumbered sub-headings stay inside their section.
2. Each section is split into chunks of about `chunk_size` characters: paragraphs and list items stay whole, tables are cut between rows with the header repeated, and every chunk starts with its section path (`Section: 9 Module-Wise System Design > 9.10 ... > 9.10.6.4 ...`) so it is findable by section number and by topic. Very long paragraphs are cut at word boundaries with `chunk_overlap`.
3. The embedding model is read from `models.registry.embedding.tag`; the Ollama base URL and timeout come from the same `models.yaml`. No cloud API or model auto-download is used.
4. ChromaDB persists vectors and metadata under `data/chromadb/`, collection `netiq_official_manuals_md` (the earlier PDF-based collection `netiq_official_manuals` is not used and can be deleted).
5. The knowledge route embeds the user query with the same model, performs cosine vector search, and passes the top chunks to the grounded knowledge agent.

## Setup and ingestion

Create a project-local environment and install dependencies through that environment's Python. This avoids installing packages into a different Python than the one running ingestion:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start Ollama and ensure the configured embedding model is already installed locally (the project has `auto_download: false`):

```bash
ollama list
ollama show qwen3-embedding:0.6b
```

From the `netiq-ai` project root, build or update the index with the same interpreter:

```bash
.\venv\Scripts\python.exe -m scripts.ingest_knowledge
```

Recreate the collection from scratch:

```bash
.\venv\Scripts\python.exe -m scripts.ingest_knowledge --force
```

The normal run is enough after a knowledge file changes. It adds only the new and changed chunks and removes the ones that are no longer in the files, so it is much quicker than a full rebuild on a server without a graphics card. Restart the backend afterwards. `--force` builds everything again and is needed only when the embedding model changes.

## Configuration

Edit `configs/models.yaml` → `models.knowledge_index` for the approved filenames, chunking, batching, collection, persistence path, and retrieval top-k, and the maximum accepted cosine distance (lower is a closer match). Change the embedding model only through `models.registry.embedding.tag` and keep that same model installed locally. If the embedding model changes, rebuild the index with `--force` because vector dimensions/semantics may differ.

## Runtime

The `KNOWLEDGE` chat path and developer `knowledge_retriever` test agent both query ChromaDB. Returned source references include document name, section and chunk IDs. If the index is missing or Ollama is unavailable, the chat response reports that the knowledge index is unavailable rather than silently falling back to unrelated files. If `chromadb` is listed by `python -m pip show chromadb` but startup reports a dependency load failure, use the same Python executable for the service and package checks, then check the Windows application-control logs; a blocked native dependency such as `grpcio` is not fixed by reinstalling the already-present ChromaDB package.

## Switching from the PDFs to the markdown files

1. Put the two `*_Knowledge_Base.md` files in `data/knowledge/` (they are already listed in `configs/models.yaml`).
2. Run `python -m scripts.ingest_knowledge --force` with Ollama running. This builds the new collection `netiq_official_manuals_md`.
3. Run `python -m scripts.eval_retrieval` to re-check retrieval quality. It now scores a hit by section (the gold section or one of its sub-sections) instead of by PDF page range. The `max_distance`, `top_n` and reranker settings in `configs/knowledge.yaml` were tuned on the PDF chunks, so re-tune them from this report if the numbers move.

The PDF reader (`pdf_sections.py`, `docx_tables.py`) is still in the code: listing a `.pdf` under `documents` indexes it the old way.
