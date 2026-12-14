from frappe.model.document import Document

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import service
from reckon_sales_agent.conversations.assistant import data_guard, data_registry


class ConvDataSkill(Document):
    """Conv Data Skill: a Company's switch (default off) for one assistant lookup. Rules: docs/conversation-agent/data-skills.md."""

    def validate(self):
        spec = data_registry.get(self.skill)   # the built-in skills plus those other apps register (hook sales_agent_data_skills)
        if spec is None:
            raise ValidationFailed("Choose one of the lookups in the list.")
        service.ensure_unique(self, ("skill",), "That lookup is already set up for this company.")
        offered = set(spec.field_names())
        for row in self.get("allowed_fields") or []:
            name = (row.fieldname or "").strip()
            if name not in offered or data_guard.forbidden_field(name):
                raise ValidationFailed(f"'{name}' is not a detail this lookup can show.")
            row.fieldname = name
        self.max_rows = max(0, min(int(self.max_rows or 0), spec.max_rows))
        self.daily_cap = max(1, int(self.daily_cap or data_guard.DEFAULT_DAILY_CAP))

    def on_update(self):
        # Every change of the switch is recorded (who, which lookup, on or off). No customer data is involved.
        service.audit(self.company, None, "data_skill_config", self.modified_by, "User",
                      {"skill": self.skill, "enabled": int(bool(self.enabled)), "auto_send": int(bool(self.enabled and self.auto_send)), "fields": len(self.get("allowed_fields") or [])})

    def on_trash(self):
        service.audit(self.company, None, "data_skill_removed", self.modified_by, "User", {"skill": self.skill})
