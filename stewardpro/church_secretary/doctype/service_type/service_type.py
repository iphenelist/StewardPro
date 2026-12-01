import frappe
from frappe.model.document import Document


class ServiceType(Document):
    def after_save(self):
        sync_collection_batch_service_type_options()

    def after_delete(self):
        sync_collection_batch_service_type_options()


def sync_collection_batch_service_type_options():
    """Keep the service_type Select options in Collection Batch in sync with active Service Type records."""
    rows = frappe.db.get_all(
        "Service Type",
        filters={"is_active": 1},
        fields=["service_type_name"],
        order_by="service_type_name asc",
    )
    names = [r.service_type_name for r in rows]

    # Sabbath Service always first (most common)
    if "Sabbath Service" in names:
        names.remove("Sabbath Service")
        names = ["Sabbath Service"] + names

    frappe.db.set_value(
        "DocField",
        {"parent": "Collection Batch", "fieldname": "service_type"},
        "options",
        "\n".join(names),
        update_modified=False,
    )
    frappe.clear_cache(doctype="Collection Batch")
