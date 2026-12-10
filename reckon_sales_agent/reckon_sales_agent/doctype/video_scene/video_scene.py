import frappe
from frappe import _
from frappe.model.document import Document

from reckon_sales_agent.media.doc_guards import resolve_company, same_company
from reckon_sales_agent.media.video.state import SCENE_STATUSES, can_move_scene


class VideoScene(Document):
    """One scene of a video job. Retried on its own; the clip itself is a temporary file, never stored here."""

    def before_validate(self):
        resolve_company(self)

    def validate(self):
        if self.status not in SCENE_STATUSES:
            frappe.throw(_("Unknown scene status."))
        same_company(self, "Video Generation Job", self.video_job, _("The video job"))
        if self.is_new():
            if frappe.db.exists("Video Scene", {"video_job": self.video_job, "scene_no": self.scene_no}):
                frappe.throw(_("This scene already exists."))
        else:
            before = self.get_db_value("status")
            if not can_move_scene(before, self.status):
                frappe.throw(_("This scene cannot move from {0} to {1}.").format(before, self.status))
