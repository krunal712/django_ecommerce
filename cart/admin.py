from typing import List

from django.contrib import admin

from .models import (
    Product,
    OrderItem,
    Order,
    ColourVariation,
    SizeVariation,
    Address,
    Payment,
    Category,
    StripePayment,
PurchaseOrder
)

from django.utils.html import format_html

@admin.register(Address)
class AddressAdmin(admin.ModelAdmin):
    list_display: List[str] = [
        'address_line_1',
        'address_line_2',
        'city',
        'zip_code',
        'address_type',
    ]

@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = (
        "id", "po_number", "order_reference", "user", "status",
        "emailed_to", "emailed_at", "created_at",
    )
    list_filter = ("status", "emailed_to", "created_at", "updated_at")
    search_fields = ("po_number", "company_name", "contact_name", "contact_email", "notes")

    # include attachment_link here so admin knows it's a read-only callable
    readonly_fields = ("created_at", "updated_at", "emailed_to", "emailed_at", "attachment_link")

    fields = (
        "order", "user", "po_number", "company_name", "contact_name", "contact_email",
        "notes", "attachment", "attachment_link",  # keep this only if it's also in readonly_fields
        "status", "emailed_to", "emailed_at", "created_at", "updated_at",
    )

    def order_reference(self, obj):
        return getattr(obj.order, "reference_number", f"ORDER-{obj.order_id}")
    order_reference.short_description = "Order"

    def attachment_link(self, obj):
        if obj.attachment and hasattr(obj.attachment, "url"):
            from django.utils.html import format_html
            return format_html('<a href="{}" target="_blank">Download</a>', obj.attachment.url)
        return "—"
    attachment_link.short_description = "Attachment"


admin.site.register(Order)
admin.site.register(Product)
admin.site.register(Payment)
admin.site.register(Category)
admin.site.register(OrderItem)
admin.site.register(SizeVariation)
admin.site.register(StripePayment)
admin.site.register(ColourVariation)
