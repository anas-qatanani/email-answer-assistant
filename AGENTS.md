# Email answer assistant

The public demo page: 100 recorded, made-up emails and what the assistant did with each. A static page, no build. `README.md` has the numbers and how it works.

- `index.html`, `style.css`, `app.js`: the page. `runs.js`: the recorded results.
- `code/`: the assistant itself (Python without packages, SQLite, Prometheus, Grafana). `code/README.md` says how it runs. `code/results/20*.json` are recorded runs: never edit them by hand.
- Run it: `python3 -m http.server` in this folder, then open the address it prints.
- After a change to `style.css` or `app.js`, raise its `?v=` number in `index.html`, or visitors keep the old file.
- Do not edit `runs.js` by hand: the numbers in `README.md` come from that run.
- This repository is public: no client data, no private paths, no keys. Every name and email stays made up.
- Test: `node --test`; for `code/` also `cd code && python3 test_assistant.py && python3 test_store.py && python3 test_run.py`. Check it at phone and desktop width, in light and dark.
