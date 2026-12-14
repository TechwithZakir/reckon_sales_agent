# Coverage map (Sales Agent)

Page `prospect-map`: prospects by city and business type as a numbered heat table (no map tiles). Click a number to open the review queue
filtered (`frappe.route_options`: city, industry, review_status). Gaps lists searched cities with under 5 prospects. CSV export is
formula-safe. Aggregation is pure (`prospectmap/aggregate.py`); the API only fetches the Company's rows and caps them.
