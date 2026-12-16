# ES1 schema request (for the lead)

Two additions. No other schema change. Needs one `bench migrate`; no data patch.

## 1. New DocType `Sales WhatsApp Connection` (one row per Company)

Our own per-Company record of a number connected through Meta Embedded Signup. The business token and the PIN are `Password` fields
(encrypted), so they never come back from the API. Add `Sales WhatsApp Connection` to the tenant-scoped DocType list in `constants.py`
(same list as `Conv Widget Config`). Folder: `reckon_sales_agent/doctype/sales_whatsapp_connection/` (json, py with `class
SalesWhatsAppConnection(Document): pass`, `__init__.py`). `unique` on `company` and on `phone_number_id` is what refuses a number that
another Company holds.

```json
{
 "doctype": "DocType",
 "module": "Reckon Sales Agent",
 "owner": "Administrator",
 "creation": "2026-12-14 12:00:00.000000",
 "modified": "2026-12-14 12:00:00.000000",
 "modified_by": "Administrator",
 "custom": 0,
 "engine": "InnoDB",
 "istable": 0,
 "issingle": 0,
 "editable_grid": 0,
 "track_changes": 0,
 "sort_field": "modified",
 "sort_order": "DESC",
 "states": [],
 "name": "Sales WhatsApp Connection",
 "autoname": "hash",
 "naming_rule": "Random",
 "title_field": "display_phone",
 "show_title_field_in_link": 1,
 "field_order": [
  "company",
  "status",
  "phone_number_id",
  "waba_id",
  "whatsapp_account",
  "display_phone",
  "verified_name",
  "access_token",
  "register_pin",
  "token_expires_on",
  "connected_on",
  "disconnected_on",
  "last_checked",
  "last_error"
 ],
 "fields": [
  {
   "fieldname": "company",
   "fieldtype": "Link",
   "label": "Company",
   "options": "Company",
   "reqd": 1,
   "read_only": 1,
   "unique": 1,
   "search_index": 1,
   "in_list_view": 1
  },
  {
   "fieldname": "status",
   "fieldtype": "Select",
   "label": "Status",
   "options": "Connected\nToken expired\nDisconnected",
   "default": "Connected",
   "reqd": 1,
   "in_list_view": 1,
   "in_standard_filter": 1
  },
  {
   "fieldname": "phone_number_id",
   "fieldtype": "Data",
   "label": "Phone number ID",
   "reqd": 1,
   "read_only": 1,
   "unique": 1,
   "search_index": 1
  },
  {
   "fieldname": "waba_id",
   "fieldtype": "Data",
   "label": "WhatsApp Business Account ID",
   "reqd": 1,
   "read_only": 1,
   "search_index": 1
  },
  {
   "fieldname": "whatsapp_account",
   "fieldtype": "Data",
   "label": "WhatsApp Account (frappe_whatsapp)",
   "read_only": 1,
   "search_index": 1
  },
  {
   "fieldname": "display_phone",
   "fieldtype": "Data",
   "label": "Number shown to customers",
   "read_only": 1
  },
  {
   "fieldname": "verified_name",
   "fieldtype": "Data",
   "label": "Verified business name",
   "read_only": 1
  },
  {
   "fieldname": "access_token",
   "fieldtype": "Password",
   "label": "Business token",
   "read_only": 1,
   "no_copy": 1,
   "hidden": 1
  },
  {
   "fieldname": "register_pin",
   "fieldtype": "Password",
   "label": "Two-step PIN (set by us, never shown)",
   "read_only": 1,
   "no_copy": 1,
   "hidden": 1
  },
  {
   "fieldname": "token_expires_on",
   "fieldtype": "Datetime",
   "label": "Token expires on",
   "read_only": 1
  },
  {
   "fieldname": "connected_on",
   "fieldtype": "Datetime",
   "label": "Connected on",
   "read_only": 1
  },
  {
   "fieldname": "disconnected_on",
   "fieldtype": "Datetime",
   "label": "Disconnected on",
   "read_only": 1
  },
  {
   "fieldname": "last_checked",
   "fieldtype": "Datetime",
   "label": "Last checked",
   "read_only": 1
  },
  {
   "fieldname": "last_error",
   "fieldtype": "Small Text",
   "label": "Last problem (plain words, no token)",
   "read_only": 1
  }
 ],
 "permissions": [
  {
   "role": "System Manager",
   "create": 1,
   "read": 1,
   "write": 1,
   "delete": 1,
   "report": 1,
   "export": 1
  },
  {
   "role": "Reckon Vendor Superuser",
   "create": 1,
   "read": 1,
   "write": 1,
   "delete": 1,
   "report": 1,
   "export": 1
  },
  {
   "role": "Reckon Sales Agent Manager",
   "read": 1,
   "report": 1
  }
 ]
}
```

## 2. New field on `Sales Agent Platform Settings`

```json
{"fieldname": "whatsapp_app_status", "fieldtype": "Select", "label": "Meta app status for WhatsApp signup",
 "options": "Unknown\nNot live\nLive", "default": "Unknown",
 "description": "Set Not live while Meta has not approved the app: customers then see \"Waiting for Meta approval\". Unknown assumes nothing."}
```
Put it right after `whatsapp_signup_config_id` in `field_order`.
