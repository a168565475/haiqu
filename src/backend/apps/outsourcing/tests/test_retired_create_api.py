import uuid

from .test_outsourcing_source_bom_api import OutsourcingSourceBomApiTests


class RetiredOutsourcingEndpointTests(OutsourcingSourceBomApiTests):
    """通用委外单与金工 P4 外发链已退役，旧接口不再注册。"""

    def test_general_outsourcing_and_metal_p4_endpoints_are_not_registered(self):
        identifier = uuid.uuid4()
        paths = (
            "/api/v1/outsourcing-orders/",
            "/api/v1/outsourcing-orders/options/",
            f"/api/v1/outsourcing-orders/{identifier}/",
            "/api/v1/metal-processing-handoffs/",
            "/api/v1/metal-processing-original-orders/",
            "/api/v1/metal-processing-unsprayed-returns/",
            "/api/v1/metal-processing-reworks/",
            "/api/v1/metal-processing-external-orders/",
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)
        response = self.client.post("/api/v1/outsourcing-orders/", {"client_request_id": str(identifier)}, format="json")
        self.assertEqual(response.status_code, 404)
