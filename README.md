# Leuko

A local-first study and research assistant. Leuko reads with you, answers doubts from your own material, and keeps what you learn as linked Markdown notes. The aim is to help you think with your material, not to replace the thinking.

## What it solves

| Problem | What Leuko does |
|---|---|
| Textbook definitions are hard to follow | Explains in plain words with an everyday example |
| General chatbots answer without your book | Answers from your pages and shows page numbers and quotes |
| Proofs run across pages | Sends the neighbouring pages together |
| Doubts are forgotten | Saves them in an Obsidian-compatible vault |
| Research papers take long to digest | Builds a structured report with page-linked points |
| Related work is hard to track | Finds similar papers and keeps them in collections |

## Features

**Study**
- PDF library with OCR for scanned books, duplicate detection and a completed shelf
- Page explanations, highlights and chapter notes
- Doubts with sources, in the side panel or in focus mode
- YouTube lectures with a synced transcript

**Connect**
- Study collections, with questions across several materials
- Concept notes, suggested bridges and a concept map
- Obsidian graph colours for chapters, concepts and doubts

**Research**
- Similar-paper search from a title or DOI, using an editable one-line motive
- Research collections with your own PDF uploads
- Questions across a collection
- Paper reports saved in the vault

## Architecture

```mermaid
flowchart LR
    UI["React + Vite UI<br/>:5173"] -->|/api| API["FastAPI backend<br/>:8000"]
    API --> Agents
    API --> Ingest["Ingest<br/>PyMuPDF, OCR, chunking"]
    Ingest --> Index["LanceDB index"]
    Agents --> Index
    Agents --> LLM["LiteLLM"]
    LLM --> Ollama
    LLM --> Cloud["OpenAI, Anthropic, Gemini,<br/>NVIDIA Build, Groq"]
    API --> Vault["StudyVault<br/>Markdown and JSON"]
    Agents --> Web["Wikipedia, arXiv, OpenAlex"]
```

```
backend/app/
  agents/     study agents
  research/   paper search, collections, reports
  api/        HTTP routes
  ingest/     PDF, OCR and video processing
  index/      vector search and reading state
  vault/      notes, links and concept map
  llm/        model access
  prompts/    agent instructions
  web/        Wikipedia lookup
  core/       errors, IDs, saved settings
frontend/src/
  pages/  components/  api/  hooks/
```

## Agents

"Agent" here means a focused piece of Python with its own prompt. There is no agent framework.

### Study

| Agent | Role |
|---|---|
| Router | Sorts each doubt: direct fact, simple explanation or proof. Detects follow-ups |
| Reader | Explains the current page and picks out key points |
| Doubt | Answers from the current page and book search, with quotes |
| Simple | Plain-word and step-by-step explanations, with Wikipedia if the book is not enough |
| Collection doubt | Answers across all materials in a study collection |
| Chapter notes | Writes a chapter summary, key concepts and likely doubts |
| Coach | Gave feedback on student guesses. Not used by the current screen |

```
Doubt -> Router -+-> direct ------> Doubt agent --(not in book)--+
                 +-> simple/proof -> Simple agent <--------------+
```

### Research

| Component | Role |
|---|---|
| Similar papers | States the paper's motive, gathers citations and searches, scores each paper 0-10 |
| Collection Q&A | Answers from the abstracts and PDF passages in a research collection |
| Report | Extracts points by section, sorts and merges them, checks against the paper, writes summary and table |

The report's final check is skipped with local Ollama models, because the whole paper does not fit in their context.

## Prerequisites

- Python 3.12 or newer
- Node.js 20.19+ or 22.12+
- [Ollama](https://ollama.com), needed for embeddings even when chat uses a cloud model
- Tesseract and Ghostscript, for scanned PDFs
- Optional: Obsidian, to browse the vault

On Ubuntu:

```bash
sudo apt install tesseract-ocr ghostscript
```

On macOS: `brew install tesseract ghostscript`. On Windows, install both and add them to `PATH`.

## Installation

From the project root:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ./backend
pip install youtube-transcript-api # for YouTube lectures

ollama pull nomic-embed-text
ollama pull qwen3:8b

cd frontend
npm install
```

## Running

Start Ollama, then use two terminals.

```bash
# Terminal 1, with the virtual environment active
cd backend
uvicorn app.main:app --reload
```

```bash
# Terminal 2
cd frontend
npm run dev
```

Open http://localhost:5173. The backend health check is at http://localhost:8000/health.

The `/api` proxy is set in `frontend/vite.config.ts`.

## Configuration

Create `backend/.env` if you need to change the defaults. Never commit it.

| Variable | Default | Purpose |
|---|---|---|
| `SA_CHAT_MODEL` | `ollama/llama3.2` | Chat model (can also be chosen in Settings) |
| `SA_EMBEDDING_MODEL` | `nomic-embed-text` | Embedding model |
| `SA_OLLAMA_BASE_URL` | `http://localhost:11434` | Where Ollama runs |
| `SA_OLLAMA_NUM_CTX` | `8192` | Local context size |
| `SA_LLM_TIMEOUT` | `600` | Seconds to wait for a model |
| `SA_DISABLE_THINKING` | `true` | Turns off model thinking where supported |
| `SA_VAULT_DIR` | `~/StudyVault` | Where notes and data are stored |
| `SA_OCR_LANGUAGE` | `eng` | Tesseract language, for example `eng+mal` |
| `SA_WEB_LOOKUP` | `true` | Allows Wikipedia lookups |
| `SA_OPENALEX_API_KEY` | empty | Raises the paper search limit |

If the VM uses Ollama on the host machine, set `SA_OLLAMA_BASE_URL` to the host's address.

## Model and API details

Choose a provider and model in **Settings**, save the key, then use **Save and test**.

| Provider | Model format | Key variable |
|---|---|---|
| Ollama | `ollama/qwen3:8b` | none |
| OpenAI | `openai/<model>` | `OPENAI_API_KEY` |
| Anthropic | `anthropic/<model>` | `ANTHROPIC_API_KEY` |
| Gemini | `gemini/<model>` | `GEMINI_API_KEY` |
| NVIDIA Build | `nvidia_nim/<model>` | `NVIDIA_NIM_API_KEY` |
| Groq | `groq/<model>` | `GROQ_API_KEY` |

Keys saved in Settings go to the OS keychain, or to an owner-only file if no keychain is available.

External services: Wikipedia and arXiv need no key. OpenAlex works without one for light use.

### Main backend routes

The UI calls these with an `/api` prefix. Interactive docs are at http://localhost:8000/docs.

| Area | Routes |
|---|---|
| Books | `/books`, `/books/{id}`, `/books/{id}/pdf`, `/books/{id}/chapters` |
| Study | `/books/{id}/doubts`, `/books/{id}/pages/{page}/explanation`, `/books/{id}/highlights` |
| Videos | `/videos`, `/books/{id}/transcript` |
| Collections | `/collections`, `/collections/{id}/doubts`, `/collections/{id}/bridges`, `/collections/{id}/map` |
| Research | `/research/paper`, `/research/analyze`, `/research/similar`, `/research/collections` |
| Reports | `/research/collections/{id}/papers/{key}/report` |
| Settings | `/settings`, `/settings/keys/{provider}`, `/settings/test` |

## User guide

### Study a book
1. Add a PDF in **Library** and wait for processing.
2. Open it, turn pages with the arrows, and use **Explain**.
3. Ask in the **Ask** tab. Say "explain simply" or "walk me through the proof" when needed.
4. Select text and press **Highlight** to save it.
5. Use **Focus on page** to hide the panel and ask from the button at the bottom.

### Analyse research papers
1. Open **Research** and create a collection.
2. In **Sources**, upload PDFs.
3. Click **Make report**. Long papers take several minutes.
4. Click a page number to check the quoted sentence.
5. Use **Ask** to compare the sources.

### Find similar papers
1. In **Find papers**, search by title or DOI and pick the right result.
2. Edit the motive until it says what you mean.
3. Mark results relevant or not, then search again.

## Data and privacy

- Books, notes, collections and reports stay in your vault.
- With a cloud model, your questions, book passages and uploaded papers are sent to that provider.
- Wikipedia, arXiv and OpenAlex receive search terms and paper identifiers.
- Treat unpublished work with care.

## Limitations

- AI answers and reports can be wrong. Check the quoted pages.
- "Quote found" shows the sentence exists, not that it is interpreted correctly.
- Figures, tables and equations may be read poorly or not at all.
- Paper search covers only what OpenAlex and arXiv return.
- YouTube captions depend on an unofficial library that can stop working.

## To be added

**Before release**
- [ ] One-command setup script
- [ ] Automated tests for agents and routes
- [ ] Add `youtube-transcript-api` to `pyproject.toml`
- [ ] License and contributing guide
- [ ] Screenshots or a demo GIF
- [ ] Testing with 5-10 students and a few researchers

**Next features**
- [ ] Comparison of papers in a collection: agreements, conflicts and gaps
- [ ] Idea validation against literature
- [ ] Export and editing of reports
- [ ] Reading figures and tables
- [ ] Web articles and EPUB
- [ ] A different model for each agent

## License

Not yet chosen. The build plan proposes MIT.
