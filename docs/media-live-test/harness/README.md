# Media live-test harness (erpdev only)

`media_run.py.txt` is saved as `.txt` so the linter skips it. It runs **after** `docs/ai-live-test/harness/pre.py.txt` (which patches the
Anthropic SDK to count tokens, installs `strict_schema` because erpdev still has the old `providers/llm.py`, and never reads or prints
the key). Join them and run on the bench as the bench user, test site only:

    cat pre.py media_run.py.txt | ssh ... "sudo -n -u reckon -H bash -lc 'cd ~/frappe-bench/sites && STAGE=2 ../env/bin/python -'"

`STAGE`: 1 smoke, 2 all briefs (prompt, carousel, storyboard), 3 long storyboards, voice-over, brand, compliance, resizer, 4 skills the app
does not call yet, 5 opus and fable comparison. It writes no records. `RES|` lines are scored cases, `OUT|` lines the answers.


## Claude-made graphics (section 9 of results.md)
- `design_run.py.txt` (route A: SVG by Claude), `gfx2_run.py.txt` (route B code execution, and the untested vision-review mode), `upload_run.py.txt` (quality check + Drive upload), `render.py.txt` (local Chrome renderer; save as render.py). Run after `pre.py` on the bench; they never print the key.
