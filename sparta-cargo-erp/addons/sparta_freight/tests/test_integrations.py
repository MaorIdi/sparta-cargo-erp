import requests

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import MockHTTPClient

from .common import ShipmentCase

PRIORITY_URL = "http://priority-mock:8000/api/shipments"


@tagged("post_install", "-at_install")
class TestSaleQuotation(ShipmentCase):

    def test_create_quotation(self):
        shipment = self.create_shipment(gross_weight=100.0, length_cm=10, width_cm=10, height_cm=10)
        shipment.action_create_quotation()

        order = shipment.sale_order_ids
        self.assertEqual(len(order), 1)
        self.assertEqual(order.partner_id, self.customer)
        self.assertEqual(order.shipment_id, shipment)
        self.assertEqual(order.order_line.product_id, self.env.ref("sparta_freight.product_air_freight"))
        self.assertEqual(order.order_line.price_unit, 325.0)
        self.assertEqual(shipment.status, "quoted")

    def test_duplicate_quotation_is_blocked(self):
        shipment = self.create_shipment()
        shipment.action_create_quotation()
        with self.assertRaises(UserError):
            shipment.action_create_quotation()
        self.assertEqual(len(shipment.sale_order_ids), 1)

    def test_quotation_requires_price(self):
        shipment = self.create_shipment(rate_per_kg=0, handling_fee=0)
        with self.assertRaises(UserError):
            shipment.action_create_quotation()


@tagged("post_install", "-at_install")
class TestPrioritySync(ShipmentCase):

    def setUp(self):
        super().setUp()
        self.shipment = self.create_shipment()
        self.shipment.write({"status": "quoted"})

    def test_sync_success(self):
        with MockHTTPClient(url=PRIORITY_URL, method="POST", return_status=201,
                            return_json={"priority_id": "PRI-00001"}) as priority:
            self.shipment.action_sync_priority()

        priority.assert_called_once()
        self.assertIn(self.shipment.name.encode(), priority.calls[0].body)
        self.assertEqual(self.shipment.priority_sync_status, "synced")
        self.assertEqual(self.shipment.priority_external_id, "PRI-00001")
        self.assertTrue(self.shipment.priority_last_sync)
        self.assertFalse(self.shipment.priority_sync_error)

    def test_sync_http_error(self):
        with MockHTTPClient(url=PRIORITY_URL, return_status=500, return_json={"error": "boom"}):
            self.shipment.action_sync_priority()

        self.assertEqual(self.shipment.priority_sync_status, "failed")
        self.assertIn("500", self.shipment.priority_sync_error)
        self.assertFalse(self.shipment.priority_external_id)

    def test_sync_connection_error_keeps_shipment_data(self):
        def refuse_connection(request):
            raise requests.ConnectionError("Connection refused")

        total_before = self.shipment.total_cost
        with MockHTTPClient(url=PRIORITY_URL, side_effect=refuse_connection):
            self.shipment.action_sync_priority()

        self.assertEqual(self.shipment.priority_sync_status, "failed")
        self.assertIn("Connection refused", self.shipment.priority_sync_error)
        self.assertEqual(self.shipment.status, "quoted")
        self.assertEqual(self.shipment.total_cost, total_before)

    def test_resync_sends_existing_priority_id(self):
        self.shipment.priority_external_id = "PRI-00007"
        with MockHTTPClient(url=PRIORITY_URL, return_status=200,
                            return_json={"priority_id": "PRI-00007"}) as priority:
            self.shipment.action_sync_priority()

        self.assertIn(b'"priority_id": "PRI-00007"', priority.calls[0].body)
        self.assertEqual(self.shipment.priority_external_id, "PRI-00007")

    def test_draft_shipment_cannot_sync(self):
        draft = self.create_shipment()
        with MockHTTPClient(url=PRIORITY_URL) as priority, self.assertRaises(UserError):
            draft.action_sync_priority()
        priority.assert_called(0)
