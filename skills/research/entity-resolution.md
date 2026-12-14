# Skill: entity resolution and safe merge

Use when a lead might already exist, or when a person asks "are these the same business?".

1. Call `list_duplicate_candidates(prospect)`: it returns confidence and reasons (Bangla and English spellings, Ltd/Enterprise
   dropped, same phone, same address). Treat 82% or more as "check this"; never merge for the user without them choosing.
2. Show `get_merge_preview(prospect, merge_into)`: fields that would be filled, records that move, any second CRM lead.
3. Merge with `merge_prospect`. Nothing is deleted; opt-outs and notes are kept. Say plainly that it can be undone.
4. If it was wrong, `undo_merge(survivor)` reverses the latest merge only.

Pitfalls: same phone with different names is often a shared line (flag, do not merge); a different city lowers the match; do
not compare across Companies; keep match code pure in `discovery/entity.py`.
