import logging

import requests

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command

_logger = logging.getLogger(__name__)

# Allowed workflow moves: current status -> statuses it may change to.
ALLOWED_TRANSITIONS = {
    "draft": ["quoted", "cancelled"],
    "quoted": ["booked", "cancelled"],
    "booked": ["departed", "cancelled"],
    "departed": ["arrived"],
    "arrived": ["completed"],
    "completed": [],
    "cancelled": [],
}

PRIORITY_URL_PARAM = "sparta_freight.priority_api_url"
PRIORITY_DEFAULT_URL = "http://priority-mock:8000"
PRIORITY_TIMEOUT_SECONDS = 10


class Shipment(models.Model):
    _name = "sparta.shipment"
    _description = "Air Cargo Shipment"
    _order = "id desc"

    _name_unique = models.Constraint(
        "UNIQUE(name)",
        "The shipment reference must be unique.",
    )

    name = fields.Char(
        string="Shipment Reference",
        required=True,
        default="New",
        readonly=True,
        copy=False,
    )
    customer_id = fields.Many2one("res.partner", string="Customer", required=True)
    origin = fields.Char(string="Origin", required=True)
    destination = fields.Char(string="Destination", required=True)
    cargo_destination = fields.Char(string="Cargo Destination", required=True)
    pieces = fields.Integer(string="Pieces", required=True)
    gross_weight = fields.Float(string="Gross Weight (kg)", required=True)
    depature_date = fields.Datetime(string="Departure Date", required=True)
    arrival_date = fields.Datetime(string="Arrival Date", required=True)
    notes = fields.Text(string="Notes")

    status = fields.Selection(
        [
            ("draft", "Draft"),
            ("quoted", "Quoted"),
            ("booked", "Booked"),
            ("departed", "Departed"),
            ("arrived", "Arrived"),
            ("completed", "Completed"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        required=True,
        default="draft",
        copy=False,
    )

    length_cm = fields.Float(string="Length (cm)", required=True)
    width_cm = fields.Float(string="Width (cm)", required=True)
    height_cm = fields.Float(string="Height (cm)", required=True)
    volumetric_weight = fields.Float(
        string="Volumetric Weight (kg)", compute="_compute_volumetric_weight", store=True
    )
    chargeable_weight = fields.Float(
        string="Chargeable Weight (kg)", compute="_compute_chargeable_weight", store=True
    )

    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    rate_per_kg = fields.Monetary(string="Rate per kg")
    fuel_surcharge_percent = fields.Float(string="Fuel Surcharge (%)")
    handling_fee = fields.Monetary(string="Handling Fee")
    base_freight_cost = fields.Monetary(
        string="Base Freight Cost", compute="_compute_costs", store=True
    )
    total_cost = fields.Monetary(string="Total Cost", compute="_compute_costs", store=True)

    sale_order_ids = fields.One2many("sale.order", "shipment_id", string="Quotations")
    sale_order_count = fields.Integer(compute="_compute_sale_order_count")

    priority_external_id = fields.Char(string="Priority ID", readonly=True, copy=False)
    priority_sync_status = fields.Selection(
        [("not_synced", "Not Synced"), ("synced", "Synced"), ("failed", "Failed")],
        string="Priority Sync Status",
        default="not_synced",
        required=True,
        readonly=True,
        copy=False,
    )
    priority_last_sync = fields.Datetime(string="Last Sync", readonly=True, copy=False)
    priority_sync_error = fields.Text(string="Last Sync Error", readonly=True, copy=False)

    # ------------------------------------------------------------------
    # ORM overrides
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == "New":
                reference = self.env["ir.sequence"].next_by_code("sparta.shipment")
                if not reference:
                    raise UserError("The 'sparta.shipment' sequence is missing.")
                vals["name"] = reference
        return super().create(vals_list)

    def write(self, vals):
        new_status = vals.get("status")
        if new_status:
            for shipment in self:
                if new_status != shipment.status and new_status not in ALLOWED_TRANSITIONS[shipment.status]:
                    raise UserError(
                        f"Shipment {shipment.name} cannot move from "
                        f"'{shipment.status}' to '{new_status}'."
                    )
        return super().write(vals)

    # ------------------------------------------------------------------
    # Computed fields
    # ------------------------------------------------------------------

    @api.depends("length_cm", "width_cm", "height_cm", "pieces")
    def _compute_volumetric_weight(self):
        for record in self:
            # IATA standard: 6000 cubic centimetres = 1 kg
            record.volumetric_weight = (
                record.length_cm * record.width_cm * record.height_cm * record.pieces
            ) / 6000

    @api.depends("gross_weight", "volumetric_weight")
    def _compute_chargeable_weight(self):
        for record in self:
            record.chargeable_weight = max(record.gross_weight, record.volumetric_weight)

    @api.depends("chargeable_weight", "rate_per_kg", "fuel_surcharge_percent", "handling_fee")
    def _compute_costs(self):
        for record in self:
            base_cost = record.chargeable_weight * record.rate_per_kg
            fuel_surcharge = base_cost * record.fuel_surcharge_percent / 100
            record.base_freight_cost = base_cost
            record.total_cost = base_cost + fuel_surcharge + record.handling_fee

    @api.depends("sale_order_ids")
    def _compute_sale_order_count(self):
        for record in self:
            record.sale_order_count = len(record.sale_order_ids)

    # ------------------------------------------------------------------
    # Constraints
    # ------------------------------------------------------------------

    @api.constrains("gross_weight")
    def _check_gross_weight(self):
        for record in self:
            if record.gross_weight <= 0:
                raise ValidationError("Gross weight must be greater than zero.")

    @api.constrains("pieces")
    def _check_pieces(self):
        for record in self:
            if record.pieces <= 0:
                raise ValidationError("Number of pieces must be greater than zero.")

    @api.constrains("length_cm", "width_cm", "height_cm")
    def _check_dimensions(self):
        for record in self:
            if min(record.length_cm, record.width_cm, record.height_cm) <= 0:
                raise ValidationError("Length, width and height must be greater than zero.")

    @api.constrains("origin", "destination")
    def _check_route(self):
        for record in self:
            if (
                record.origin
                and record.destination
                and record.origin.strip().upper() == record.destination.strip().upper()
            ):
                raise ValidationError("Origin and destination cannot be the same.")

    @api.constrains("depature_date", "arrival_date")
    def _check_dates(self):
        for record in self:
            if (
                record.depature_date
                and record.arrival_date
                and record.arrival_date <= record.depature_date
            ):
                raise ValidationError("Arrival date must be after departure date.")

    @api.constrains("rate_per_kg", "fuel_surcharge_percent", "handling_fee")
    def _check_pricing(self):
        for record in self:
            if min(record.rate_per_kg, record.fuel_surcharge_percent, record.handling_fee) < 0:
                raise ValidationError("Pricing values cannot be negative.")

    # ------------------------------------------------------------------
    # Workflow actions (form buttons)
    # ------------------------------------------------------------------

    def action_book(self):
        self.write({"status": "booked"})

    def action_depart(self):
        self.write({"status": "departed"})

    def action_arrive(self):
        self.write({"status": "arrived"})

    def action_complete(self):
        self.write({"status": "completed"})

    def action_cancel(self):
        self.write({"status": "cancelled"})

    # ------------------------------------------------------------------
    # Sales integration
    # ------------------------------------------------------------------

    def action_create_quotation(self):
        """Create a sales quotation priced from this shipment and mark it as quoted."""
        self.ensure_one()
        if self.status not in ("draft", "quoted"):
            raise UserError("Quotations can only be created for draft or quoted shipments.")
        if self.sale_order_ids.filtered(lambda order: order.state != "cancel"):
            raise UserError("This shipment already has an active quotation.")
        if self.total_cost <= 0:
            raise UserError("Set the shipment pricing before creating a quotation.")

        product = self.env.ref("sparta_freight.product_air_freight")
        order = self.env["sale.order"].create({
            "partner_id": self.customer_id.id,
            "shipment_id": self.id,
            "order_line": [
                Command.create({
                    "product_id": product.id,
                    "name": (
                        f"Air freight {self.name}: {self.origin} - {self.destination}, "
                        f"{self.chargeable_weight:.2f} kg chargeable"
                    ),
                    "product_uom_qty": 1,
                    "price_unit": self.total_cost,
                }),
            ],
        })
        self.status = "quoted"
        return self.action_view_sale_orders(order)

    def action_view_sale_orders(self, orders=False):
        self.ensure_one()
        orders = orders or self.sale_order_ids
        action = {
            "type": "ir.actions.act_window",
            "name": "Quotations",
            "res_model": "sale.order",
            "domain": [("id", "in", orders.ids)],
            "view_mode": "list,form",
        }
        if len(orders) == 1:
            action.update(view_mode="form", res_id=orders.id)
        return action

    # ------------------------------------------------------------------
    # Mock Priority ERP integration
    # ------------------------------------------------------------------

    def _prepare_priority_payload(self):
        self.ensure_one()
        return {
            "reference": self.name,
            "priority_id": self.priority_external_id or None,
            "customer_name": self.customer_id.name,
            "origin": self.origin,
            "destination": self.destination,
            "pieces": self.pieces,
            "chargeable_weight_kg": self.chargeable_weight,
            "total_cost": self.total_cost,
            "currency": self.currency_id.name,
            "status": self.status,
            "departure_date": self.depature_date.isoformat(),
            "arrival_date": self.arrival_date.isoformat(),
        }

    def action_sync_priority(self):
        """Send shipments to the mock Priority ERP and record the result on each shipment.

        Errors are stored on the shipment instead of raised, so the failed
        status is saved and the shipment data itself is never changed.
        """
        base_url = self.env["ir.config_parameter"].sudo().get_str(
            PRIORITY_URL_PARAM, PRIORITY_DEFAULT_URL
        )
        if self.filtered(lambda shipment: shipment.status in ("draft", "cancelled")):
            raise UserError("Draft and cancelled shipments cannot be synchronized.")

        for shipment in self:
            try:
                response = requests.post(
                    f"{base_url}/api/shipments",
                    json=shipment._prepare_priority_payload(),
                    timeout=PRIORITY_TIMEOUT_SECONDS,
                )
                response.raise_for_status()
                priority_id = response.json()["priority_id"]
            except (requests.RequestException, ValueError, KeyError) as error:
                _logger.warning("Priority sync failed for %s: %s", shipment.name, error)
                shipment.write({
                    "priority_sync_status": "failed",
                    "priority_sync_error": str(error),
                })
                continue

            _logger.info(
                "Priority sync succeeded for %s (HTTP %s, Priority ID %s)",
                shipment.name, response.status_code, priority_id,
            )
            shipment.write({
                "priority_external_id": priority_id,
                "priority_sync_status": "synced",
                "priority_last_sync": fields.Datetime.now(),
                "priority_sync_error": False,
            })
