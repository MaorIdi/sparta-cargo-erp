from odoo import models, fields, api
from odoo.exceptions import ValidationError

class Shipment(models.Model):
    _name = "sparta.shipment"
    _description = "Air Cargo Shipment"

    # Your implementation here
    name = fields.Char(string="Name", required=True)
    customer_id = fields.Many2one('res.partner', string="Customer ID", required=True)
    origin = fields.Char(string="Origin", required=True)
    destination = fields.Char(string="Destination", required=True)
    cargo_destination = fields.Char(string="Cargo Destination", required=True)
    pieces = fields.Integer(string="Pieces", required=True)
    gross_weight = fields.Float(string="Gross Weight", required=True)
    depature_date = fields.Datetime(string="Departure Date", required=True)
    arrival_date = fields.Datetime(string="Arrival Date", required=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('in_transit', 'In Transit'),
        ('delivered', 'Delivered')
    ], string="State", required=True)
    notes = fields.Text(string="Notes")

    status = fields.Selection([
        ('draft', 'Draft'),
        ('quoted', 'Quoted'),
        ('booked', 'Booked'),
        ('departed', 'Departed'),
        ('arrived', 'Arrived'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled')
    ], string="Status", required=True, default='pending')

    length_cm = fields.Float(string="Length (cm)", required=True)
    width_cm = fields.Float(string="Width (cm)", required=True)
    height_cm = fields.Float(string="Height (cm)", required=True)
    volumetric_weight = fields.Float(string="Volumetric Weight", compute="_compute_volumetric_weight", store=True)
    chargeable_weight = fields.Float(string="Chargeable Weight", compute="_compute_chargeable_weight", store=True)

    @api.depends('length_cm', 'width_cm', 'height_cm', "pieces")
    def _compute_volumetric_weight(self):
        for record in self:
            record.volumetric_weight = (record.length_cm * record.width_cm * record.height_cm * record.pieces) / 6000

    @api.depends('gross_weight', 'volumetric_weight')
    def _compute_chargeable_weight(self):
        for record in self:
            record.chargeable_weight = max(record.gross_weight, record.volumetric_weight)


    @api.constrains('gross_weight')
    def _check_gross_weight(self):
        for record in self:
            if record.gross_weight <= 0 :
                raise ValidationError("Gross weight cannot be negative or zero.")

    @api.constrains('pieces')
    def _check_pieces(self):
        for record in self:
            if record.pieces <= 0:
                raise ValidationError("Number of pieces cannot be negative or zero.")


    @api.constrains("origin", "destination")
    def _check_route(self):
        for record in self:
            if record.origin == record.destination:
                raise ValidationError("Origin and destination cannot be the same.")


    @api.constrains("depature_date", "arrival_date")
    def _check_dates(self):
        for record in self:
            if (
                record.depature_date
                and record.arrival_date
                and record.arrival_date <= record.depature_date
            ):
                raise ValidationError(
                    "Arrival date must be after departure date."
                )