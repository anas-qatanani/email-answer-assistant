# Email answer assistant

Explore 100 recorded customer emails in English and Swedish. Pick a message to see what the assistant did and why. The original run used local models on a laptop. This page replays the results without calling a model or sending any email.

**See the code:** [`code/`](code/README.md) starts with one Docker command, with a Grafana dashboard.

**Try it:** https://anas-qatanani.github.io/email-answer-assistant/

**Original interface (32 s):** [demo.mp4](https://anas-qatanani.github.io/email-answer-assistant/demo.mp4)

The firm (Älvkant Industridelar AB), the people and all 100 emails are made up. No client data.

## Result on 100 test emails

| Confidence threshold | Drafts | Orders routed | Skipped | Human review |
|---|---:|---:|---:|---:|
| 0.6 | 34 | 17 | 11 | 38 |
| 0.7 (default) | 33 | 16 | 10 | 41 |
| 0.8 | 29 | 16 | 7 | 48 |

At the default threshold, 85 of 100 decisions matched the expected action. The other 15 went to a person even though the test expected an automated action. All 59 automated decisions matched their labels. This measures routing, not the accuracy of every sentence in a draft. A person still decides whether to send a reply.

- Sorting right: 91/100. Right document found first: 38/42.
- The whole run takes about 6 minutes on a 16 GB laptop.

## How it works

1. **Sort.** A small decision model says: question, order, complaint or other, how sure it is, and whether the sender asks for a person.
2. **Find.** A search model finds the three closest parts of the firm's documents.
3. **Write.** A writer model (Gemma 4 E4B) drafts the reply from those parts only, in the customer's language (Swedish or English).
4. **Check.** The decision model checks that every price, time and number in the draft is in the sources. If not, a person takes it.

Below the **confidence threshold**, a person decides. Orders go to the order flow ([order email → sheet](https://anas-qatanani.github.io/order-email-to-sheet/)); complaints always go to a person.

## How it was built

- Local and free: Ollama on one MacBook Air, no cloud, no API costs.
- The decision model was picked in a contest on the same 100 emails against a general 2B model.
- One model in memory at a time, so it runs on a 16 GB laptop next to other apps.
- Runs in Docker too; the models stay in Ollama on the host.

The page in this folder is the demo. The code that made the results is in [`code/`](code/README.md).

---
Built by Anas Qatanani · [AI-Driven](https://www.linkedin.com/company/ai-driven-tech) · [Book a 15-min call](https://calendly.com/anas-aidriven/15min)
