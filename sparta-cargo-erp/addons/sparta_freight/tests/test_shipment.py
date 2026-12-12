from datetime import datetime

from psycopg2 import IntegrityError

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ShipmentCase


@tagged("post_install", "-at_install")
class TestShipment(ShipmentCase):

    def test_weight_calculations(self):
        # 2 pieces x 100 x 50 x 40 cm = 400,000 cm3 / 6000 = 66.67 kg
        shipment = self.create_shipment()
        self.assertAlmostEqual(shipment.volumetric_weight, 66.67, places=2)
        self.assertAlmostEqual(shipment.chargeable_weight, 66.67, places=2)

        shipment.gross_weight = 120.0
        self.assertEqual(shipment.chargeable_weight, 120.0)

    def test_invalid_shipment_data(self):
        invalid_values = [
            {"gross_weight": 0},
            {"pieces": 0},
            {"height_cm": -1},
            {"origin": "TLV", "destination": " tlv "},
            {"arrival_date": datetime(2027, 1, 9, 8, 0)},
            {"rate_per_kg": -1},
            {"handling_fee": -5},
        ]
        for values in invalid_values:
            with self.subTest(values=values), self.assertRaises(ValidationError):
                self.create_shipment(**values)

    def test_reference_from_sequence(self):
        first = self.create_shipment()
        second = self.create_shipment(name="New")
        self.assertTrue(first.name.startswith("SPT-"))
        self.assertTrue(second.name.startswith("SPT-"))
        self.assertNotEqual(first.name, second.name)

    def test_existing_reference_is_kept(self):
        shipment = self.create_shipment(name="AWB-LEGACY-1")
        self.assertEqual(shipment.name, "AWB-LEGACY-1")

    def test_create_multiple_records(self):
        vals = {
            "customer_id": self.customer.id,
            "origin": "TLV",
            "destination": "LHR",
            "cargo_destination": "London",
            "pieces": 1,
            "gross_weight": 10.0,
            "length_cm": 10.0,
            "width_cm": 10.0,
            "height_cm": 10.0,
            "depature_date": datetime(2027, 2, 1, 8, 0),
            "arrival_date": datetime(2027, 2, 1, 14, 0),
        }
        shipments = self.env["sparta.shipment"].create([vals, dict(vals)])
        self.assertEqual(len(shipments), 2)
        self.assertEqual(len(set(shipments.mapped("name"))), 2)

    def test_copy_gets_new_reference_and_resets_state(self):
        shipment = self.create_shipment()
        shipment.action_create_quotation()
        duplicate = shipment.copy()
        self.assertNotEqual(duplicate.name, shipment.name)
        self.assertTrue(duplicate.name.startswith("SPT-"))
        self.assertEqual(duplicate.status, "draft")
        self.assertFalse(duplicate.sale_order_ids)

    @mute_logger("odoo.sql_db")
    def test_reference_is_unique(self):
        self.create_shipment(name="AWB-DUP")
        with self.assertRaises(IntegrityError):
            self.create_shipment(name="AWB-DUP")

    def test_pricing(self):
        shipment = self.create_shipment(gross_weight=100.0, length_cm=10, width_cm=10, height_cm=10)
        # chargeable 100 kg x 2.5 = 250; fuel 10% = 25; handling 50
        self.assertEqual(shipment.base_freight_cost, 250.0)
        self.assertEqual(shipment.total_cost, 325.0)

        shipment.rate_per_kg = 3.0
        self.assertEqual(shipment.base_freight_cost, 300.0)
        self.assertEqual(shipment.total_cost, 380.0)

    def test_valid_workflow(self):
        shipment = self.create_shipment()
        shipment.action_create_quotation()
        self.assertEqual(shipment.status, "quoted")
        for action, expected_status in [
            (shipment.action_book, "booked"),
            (shipment.action_depart, "departed"),
            (shipment.action_arrive, "arrived"),
            (shipment.action_complete, "completed"),
        ]:
            action()
            self.assertEqual(shipment.status, expected_status)

    def test_cancel_before_departure(self):
        shipment = self.create_shipment()
        shipment.action_cancel()
        self.assertEqual(shipment.status, "cancelled")

    def test_invalid_workflow_transitions(self):
        shipment = self.create_shipment()
        with self.assertRaises(UserError):
            shipment.action_depart()
        with self.assertRaises(UserError):
            shipment.write({"status": "completed"})

        shipment.write({"status": "quoted"})
        shipment.action_book()
        shipment.action_depart()
        with self.assertRaises(UserError):
            shipment.action_cancel()
        self.assertEqual(shipment.status, "departed")
