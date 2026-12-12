from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    shipment_id = fields.Many2one(
        "sparta.shipment",
        string="Shipment",
        readonly=True,
        copy=False,
        index=True,
        ondelete="set null",
    )
