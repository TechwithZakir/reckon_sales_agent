# Live-test harness (erpdev only)

Plain Python files (saved as `.py.txt` so the linter skips them; rename to `.py` to use) that run **on the erpdev bench** with `frappe.init(site="erpdev.reckon.tech")` (see `pre.py`). Run one with
`cd ~/frappe-bench/sites && ../env/bin/python - < file.py` as the bench user. `pre.py` patches the Anthropic SDK in the process to
count tokens and latency per call and can force a model per run (`force_model`); it never reads or prints the API key (the key
is only used inside the app's own `get_llm`). `seed.py` creates the test articles (slug prefix `ait-`) and the assistant settings
row. `rag.py` (set `LANG`, `LIMIT`, `MODEL` on its first line) runs the eval questions through the playground. `batt.py` runs the
feature battery, `skills_run.py` every skill, `sweep.py` sends all 66 output schemas, `extra.py` the fallback and Banglish checks.
Refuse to run against anything but a test site.
