# The code behind the demo

Customer emails answered from a firm's own documents, on small AI models that run on one laptop. When the assistant is not sure, a person decides. No email leaves the computer.

The firm, the people and all 100 emails are made up. The models do the reading and writing. Plain code decides what happens.

## See it in one minute

Needs Docker with Compose. No models, no keys, no login.

```bash
git clone https://github.com/anas-qatanani/email-answer-assistant.git
cd email-answer-assistant/code
docker compose up --build
```

Open http://localhost:3000 for the dashboard. It shows the recorded runs of the 100 test emails.

![The dashboard after the recorded runs](dashboard.png)

## How it works

```mermaid
flowchart LR
  E[Email] --> S[Sort<br/>decision model]
  S -- not sure, complaint,<br/>asks for a person --> P[A person]
  S -- order --> O[Order flow]
  S -- question --> F[Find<br/>embeddings]
  F -- no good match --> P
  F --> W[Write<br/>Gemma 4 E4B]
  W --> C[Check<br/>against the sources]
  C -- fact not in the sources --> P
  C --> D[Draft, a person sends it]
```

| File | What it does |
|---|---|
| `assistant.py` | sort, find, write, check, and the rules for who handles an email |
| `run.py` | runs all test emails with one model in memory at a time, and prints a score card |
| `store.py` | keeps every run in SQL; checks each number in a draft with plain code |
| `metrics.py` | gives the results to Prometheus |
| `monitoring/` | Prometheus, 4 alert rules and the Grafana dashboard |
| `contest.py` | how the sorting model was picked: 3 models on the same 100 emails |
| `docs/`, `emails-100.json` | the firm's documents and the labelled test emails |

There are no Python packages to install.

## Results

Two full runs of the same 100 emails on a MacBook Air with 16 GB. A person decides when the assistant is less than 70% sure.

| Run | Handled | Handled wrong | Sent to a person | Drafts | Drafts with an unknown number | Sorted right | Right document first |
|---|---:|---:|---:|---:|---:|---:|---:|
| 19 October 2026 | 59 | 0 | 41 | 33 | 0 | 91 of 100 | 38 of 42 |
| 27 December 2026 | 58 | 0 | 42 | 32 | 0 | 91 of 100 | 38 of 42 |

"Handled wrong" means that the assistant drafted, passed on or skipped an email where the label says something else. The December run took about 5.5 minutes. An AI agent also read its 32 drafts next to the firm's documents and found no wrong fact.

What this does not prove: the labels say which *action* is right, not that every sentence in a draft is good. That is why a person sends each reply. The test emails are made up, so a real firm needs its own test set first.

## Run the 100 emails yourself

Needs [Ollama](https://ollama.com) and about 8 GB of disk for the models.

```bash
ollama pull strands-decider:2b
ollama pull qwen3-embedding:0.6b && ollama create qwen3-embedding-1k -f Modelfile.embedder
ollama pull hf.co/unsloth/gemma-4-E4B-it-qat-GGUF:UD-Q4_K_XL && ollama create gemma4-e4b-local -f Modelfile.writer

SURE=0.6 python3 run.py emails-100.json     # on this computer
docker compose run --rm -e SURE=0.6 metrics python run.py emails-100.json   # or in Docker: the run shows up on the dashboard
```

`python3 store.py` prints every run saved on this computer. Tests: `python3 test_assistant.py && python3 test_store.py && python3 test_run.py`.

## Choices

- **Sending work to a person is a result, not a failure.** A wrong answer costs a firm more than a question to a colleague.
- **A model does not grade itself alone.** Prices, times and numbers are also compared by plain code.
- **SQLite, not a server.** One computer writes one run at a time. Several users at once would need PostgreSQL.
- **Compared in memory, no vector database.** The firm has 5 short documents. Thousands of documents would need one.
- **One model in memory at a time.** It is slower for a single email, but it fits on a laptop with 16 GB.
