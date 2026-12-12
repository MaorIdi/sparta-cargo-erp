from datetime import datetime

from odoo.tests import TransactionCase


class ShipmentCase(TransactionCase):
    """Shared customer and valid shipment values for the shipment tests."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create({"name": "Test Customer"})

    def create_shipment(self, **overrides):
        vals = {
            "customer_id": self.customer.id,
            "origin": "TLV",
            "destination": "JFK",
            "cargo_destination": "New York warehouse",
            "pieces": 2,
            "gross_weight": 50.0,
            "length_cm": 100.0,
            "width_cm": 50.0,
            "height_cm": 40.0,
            "depature_date": datetime(2027, 1, 10, 8, 0),
            "arrival_date": datetime(2027, 1, 10, 20, 0),
            "rate_per_kg": 2.5,
            "fuel_surcharge_percent": 10.0,
            "handling_fee": 50.0,
        }
        vals.update(overrides)
        return self.env["sparta.shipment"].create(vals)
