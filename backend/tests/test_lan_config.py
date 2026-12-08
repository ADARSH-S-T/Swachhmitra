from app import create_app
from app.config import DevelopmentConfig, ProductionConfig


def test_development_vs_production_cors_and_debug():
    dev_app = create_app(DevelopmentConfig)
    dev_client = dev_app.test_client()

    # Private LAN IP on port 5173 is allowed in DevelopmentConfig
    lan_res = dev_client.get(
        "/api/health", headers={"Origin": "http://192.168.1.42:5173"}
    )
    assert lan_res.status_code == 200
    assert lan_res.headers.get("Access-Control-Allow-Origin") == "http://192.168.1.42:5173"

    # Public/arbitrary origin is NOT allowed in DevelopmentConfig
    pub_res = dev_client.get(
        "/api/health", headers={"Origin": "https://evil.example.com"}
    )
    assert pub_res.status_code == 200
    assert pub_res.headers.get("Access-Control-Allow-Origin") is None

    # ProductionConfig keeps DEBUG=False and blocks unlisted LAN IPs
    assert ProductionConfig.DEBUG is False
    prod_app = create_app(ProductionConfig)
    prod_client = prod_app.test_client()
    prod_lan_res = prod_client.get(
        "/api/health", headers={"Origin": "http://192.168.1.42:5173"}
    )
    assert prod_lan_res.headers.get("Access-Control-Allow-Origin") is None
