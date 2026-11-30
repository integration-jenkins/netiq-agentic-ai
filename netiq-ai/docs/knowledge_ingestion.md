# Offline NETIQ document ingestion and retrieval

## Approved source boundary

The vector pipeline reads **only** the two filenames listed under `models.knowledge_index.documents` in `configs/models.yaml`: the NETIQ Solution Document and NETIQ User Manual. It does not crawl the rest of `data/knowledge`, `knowledge_base/`, or other folders. The legacy fixed-Q&A JSON matcher is disabled (`fixed_qa_enabled: false`) so factual knowledge answers flow through this PDF-backed index instead. Each extracted chunk records its source filename, page number, chunk number, document title, and relative source path.

## Architecture

1. PyMuPDF extracts text page by page from the configured PDFs.
2. Text is normalized and split into overlapping chunks (`chunk_size`, `chunk_overlap`).
3. The embedding model is read from `models.registry.embedding.tag`; the Ollama base URL and timeout come from the same `models.yaml`. No cloud API or model auto-download is used.
4. ChromaDB persists vectors and metadata under `data/chromadb/`, collection `netiq_official_manuals`.
5. The knowledge route embeds the user query with the same model, performs cosine vector search, and passes the top chunks to the grounded knowledge agent.

## Setup and ingestion

Install the dependencies in the project environment:

```bash
pip install -r requirements.txt
```

Start Ollama and ensure the configured embedding model is already installed locally (the project has `auto_download: false`):

```bash
ollama list
ollama show qwen3-embedding:0.6b
```

From the `netiq-ai` project root, build or update the index:

```bash
python -m scripts.ingest_knowledge
```

Recreate the collection from scratch:

```bash
python -m scripts.ingest_knowledge --force
```

The normal run is idempotent: chunk IDs are content-addressed and re-ingestion upserts them. If a PDF changes, old chunks from that PDF may remain; use `--force` to guarantee a clean rebuild.

## Configuration

Edit `configs/models.yaml` → `models.knowledge_index` for the two approved filenames, chunking, batching, collection, persistence path, and retrieval top-k, and the maximum accepted cosine distance (lower is a closer match). Change the embedding model only through `models.registry.embedding.tag` and keep that same model installed locally. If the embedding model changes, rebuild the index with `--force` because vector dimensions/semantics may differ.

## Runtime

The `KNOWLEDGE` chat path and developer `knowledge_retriever` test agent both query ChromaDB. Returned source references include document name and page/chunk IDs. If the index is missing or Ollama is unavailable, the chat response reports that the knowledge index is unavailable rather than silently falling back to unrelated files.
