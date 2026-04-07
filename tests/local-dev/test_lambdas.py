import unittest
from unittest.mock import MagicMock, patch
import json
import os
import sys
import hashlib

# Add the lambda directory to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import geo_router
import sync_profile

class TestGeoRouter(unittest.TestCase):
    def get_headers(self, token="Bearer LOGI_ID_TEST", country="US"):
        secret = "DEV_MOCK_KEY"
        import hmac
        sig = "SIG_" + hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()[:16]
        return {
            "Authorization": token,
            "X-Logi-Signature": sig,
            "CloudFront-Viewer-Country": country
        }

    def test_eu_routing(self):
        # Test Germany (DE)
        event = {"headers": self.get_headers(country="DE")}
        with patch.dict(os.environ, {"AWS_REGION": "us-east-1"}):
            res = geo_router.lambda_handler(event, None)
            self.assertEqual(res["statusCode"], 307)
            self.assertEqual(res["headers"]["X-User-Residency"], "EU")

    def test_uk_routing(self):
        # Test UK (GB) - Newly added
        event = {"headers": self.get_headers(country="GB")}
        with patch.dict(os.environ, {"AWS_REGION": "us-east-1"}):
            res = geo_router.lambda_handler(event, None)
            self.assertEqual(res["statusCode"], 307)
            self.assertEqual(res["headers"]["X-User-Residency"], "EU")

    def test_swiss_routing(self):
        # Test Switzerland (CH) - Newly added
        event = {"headers": self.get_headers(country="CH")}
        with patch.dict(os.environ, {"AWS_REGION": "us-east-1"}):
            res = geo_router.lambda_handler(event, None)
            self.assertEqual(res["statusCode"], 307)
            self.assertEqual(res["headers"]["X-User-Residency"], "EU")

    def test_us_routing(self):
        # Test US
        event = {"headers": self.get_headers(country="US")}
        with patch.dict(os.environ, {"AWS_REGION": "us-east-1"}):
            res = geo_router.lambda_handler(event, None)
            self.assertEqual(res["statusCode"], 200)
            self.assertEqual(res["headers"]["X-User-Residency"], "US")

class TestSyncProfile(unittest.TestCase):
    @patch('sync_profile.get_db_client')
    def test_sync_success(self, mock_get_client):
        mock_client = MagicMock()
        mock_get_client.return_value = mock_client
        
        event = {
            "residency_context": {"data_residency": "EU", "write_region": "eu-central-1"},
            "body": json.dumps({
                "user_id": "user123",
                "profile_id": "prof456",
                "macros": {"m1": "act1"}
            })
        }
        
        res = sync_profile.lambda_handler(event, None)
        self.assertEqual(res["statusCode"], 200)
        mock_client.put_item.assert_called_once()
        
        # Verify region selection
        mock_get_client.assert_called_with("eu-central-1")

    def test_missing_context(self):
        event = {"body": "{}"}
        res = sync_profile.lambda_handler(event, None)
        self.assertEqual(res["statusCode"], 400)
        self.assertIn("Missing residency_context", res["body"])

if __name__ == '__main__':
    unittest.main()
