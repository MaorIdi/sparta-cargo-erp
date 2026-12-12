"""Mock Priority ERP REST API.

This is a simulation for local development. It is not connected to a real
Priority installation. Data is kept in memory and lost when the service stops.

Endpoints:
    GET  /api/shipments              list received shipments
    POST /api/shipments              create or update a shipment (idempotent by "reference")
"""

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REQUIRED_FIELDS = ("reference", "customer_name", "origin", "destination", "total_cost")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
shipments_by_reference = {}


class PriorityMockHandler(BaseHTTPRequestHandler):

    def _send_json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path != "/api/shipments":
            return self._send_json(404, {"error": "Not found"})
        return self._send_json(200, list(shipments_by_reference.values()))

    def do_POST(self):
        if self.path != "/api/shipments":
            return self._send_json(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length))
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            return self._send_json(400, {"error": "Body must be a JSON object"})

        missing = [name for name in REQUIRED_FIELDS if not payload.get(name)]
        if missing:
            return self._send_json(422, {"error": f"Missing fields: {', '.join(missing)}"})

        # Idempotency: the Odoo reference is the business key, so sending the
        # same shipment twice updates one Priority record instead of creating two.
        existing = shipments_by_reference.get(payload["reference"])
        if existing:
            payload["priority_id"] = existing["priority_id"]
            status = 200
        else:
            payload["priority_id"] = f"PRI-{len(shipments_by_reference) + 1:05d}"
            status = 201

        shipments_by_reference[payload["reference"]] = payload
        logging.info("%s shipment %s as %s", "Updated" if status == 200 else "Created",
                     payload["reference"], payload["priority_id"])
        return self._send_json(status, {"priority_id": payload["priority_id"]})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), PriorityMockHandler).serve_forever()
