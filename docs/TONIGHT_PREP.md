# Tonight's prep (each of us, separately)

The brief says: *"Read, set up your environment and prepare your data pipeline plan the evening before. The new requirement is announced at kickoff, so the final solution is built on the day."*
So tonight: **read, install, plan, try things out in scratch folders.** Don't build the final code and push it in tomorrow; the commit history must show it being built on the day.

## Everyone
- [ ] Read the Track A brief fully, then the main README, then **your** role guide, then `contracts/`.
- [ ] Python 3.10+ (`python --version`), Git, Docker Desktop running (`docker run hello-world`).
- [ ] Logged in to **your own** GitHub on your laptop (`git config --global user.name / user.email`).
- [ ] Your AI coding tool set up (Claude Code / Cursor / Copilot…).
- [ ] Start a note: "times the AI was wrong". You'll need one good example each for AI_USAGE.md.

## Member 1
- [ ] `docker run -e POSTGRES_PASSWORD=x -p 5432:5432 postgres:16` works; connect with `psql` or DBeaver.
- [ ] Practise: `EXPLAIN (ANALYZE, BUFFERS)` on a table with 50K rows, before/after an index. Know what Seq Scan / Index Scan / Index Only Scan / Bitmap Heap Scan mean.
- [ ] Practise `SUM() OVER (PARTITION BY ...)` and `INSERT ... ON CONFLICT`.
- [ ] Read the policy draft; decide any number changes now and tell Member 2.
- [ ] Plan the scenario table (Task 1.3) and the fake vendor list on paper.
- [ ] `pip install psycopg[binary] faker reportlab`, and check reportlab can make a simple PDF.

## Member 2
- [ ] Get a free LLM API key (Gemini or Groq) **or** install Ollama + a small model (e.g. `llama3.1:8b` / `qwen2.5:7b`). Test one call that returns JSON. Store the key in a local `.env`, never in code.
- [ ] Try extracting fields from the 6 bills in `contracts/samples/` by hand with your prompt. Note what goes wrong.
- [ ] Write the list of regex patterns you'll need (dates, amounts, GSTIN, time).
- [ ] Decide the ambiguous policy cases: is a cab at exactly 21:00 allowed? Is exactly ₹800 allowed? (Recommended: 21:00 not allowed ("after"); ₹800 allowed ("up to").)
- [ ] `pip install pydantic jsonschema pdfplumber pytest`

## Member 3
- [ ] Build a throwaway FastAPI hello-world with `/health`, run it with uvicorn, open `/docs`.
- [ ] Practise `TestClient` + pytest on it.
- [ ] Look at how to get the commit SHA: `git rev-parse --short HEAD`, passing it as an env var / Docker build arg.
- [ ] Draft the Makefile targets on paper (`setup`, `run`, `test`, `eval`).
- [ ] Read GitHub Actions basics: a workflow with a Postgres service container.
- [ ] `pip install fastapi uvicorn pydantic-settings httpx pytest ruff`

## Agree before sleeping (team chat)
- [ ] Who is Member 1 / 2 / 3, and who is the repo owner
- [ ] Everyone's GitHub username (the owner adds them tomorrow at 10:15)
- [ ] LLM provider and model
- [ ] Any change to policy numbers
