import unittest
import boto3
import json
import os
import hashlib
from moto import mock_aws

# Import handlers using PYTHONPATH logic
import geo_router
import sync_profile

@mock_aws
class TestIntegration(unittest.TestCase):
    def setUp(self):
        os.environ["AWS_DEFAULT_REGION"] = "us-east-1"
        os.environ["DYNAMODB_TABLE"] = "logi-hardware-profiles"
        
        self.dynamodb_us = boto3.client("dynamodb", region_name="us-east-1")
        self.dynamodb_eu = boto3.client("dynamodb", region_name="eu-central-1")
        
        table_schema = {
            "TableName": "logi-hardware-profiles",
            "KeySchema": [
                {"AttributeName": "user_id", "KeyType": "HASH"},
                {"AttributeName": "profile_id", "KeyType": "RANGE"}
            ],
            "AttributeDefinitions": [
                {"AttributeName": "user_id", "AttributeType": "S"},
                {"AttributeName": "profile_id", "AttributeType": "S"}
            ],
            "BillingMode": "PAY_PER_REQUEST"
        }
        
        self.dynamodb_us.create_table(**table_schema)
        self.dynamodb_eu.create_table(**table_schema)

    def get_headers(self, token="Bearer LOGI_ID_TEST", country="US"):
        secret = "DEV_MOCK_KEY"
        import hmac
        sig = "SIG_" + hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()[:16]
        return {
            "Authorization": token,
            "X-Logi-Signature": sig,
            "CloudFront-Viewer-Country": country
        }

    def test_full_sync_flow_eu_user(self):
        # 1. User from GB hits the router on the US endpoint (redirect expected)
        router_event = {
            "headers": self.get_headers(country="GB")
        }
        os.environ["AWS_REGION"] = "us-east-1"
        geo_router.CURRENT_REGION = "us-east-1"
        
        router_response = geo_router.lambda_handler(router_event, None)
        self.assertEqual(router_response["statusCode"], 307)
        
        # 2. User follows redirect to EU endpoint
        os.environ["AWS_REGION"] = "eu-central-1"
        geo_router.CURRENT_REGION = "eu-central-1"
        
        router_response_eu = geo_router.lambda_handler(router_event, None)
        self.assertEqual(router_response_eu["statusCode"], 200)
        
        body = json.loads(router_response_eu["body"])
        residency_context = {
            "data_residency": body["residency"],
            "write_region": body["region"],
            "org_type": body.get("org_type", "CONSUMER"),
            "residency_status": body.get("residency_status", "STANDARD")
        }
        
        # 3. Pass context and payload to sync_profile
        sync_event = {
            "residency_context": residency_context,
            "body": json.dumps({
                "user_id": "usr_gb_001",
                "profile_id": "prof_kbd_1",
                "version": 1,
                "macros": {"key_a": "action_x"}
            })
        }
        
        sync_response = sync_profile.lambda_handler(sync_event, None)
        self.assertEqual(sync_response["statusCode"], 200)
        
        # 4. Verify CloudWatch Metrics
        cw_eu = boto3.client("cloudwatch", region_name="eu-central-1")
        metrics_eu = cw_eu.list_metrics(Namespace="LogiSync/SyncEngine")["Metrics"]
        self.assertTrue(any(m["MetricName"] == "ProfileSyncSuccess" for m in metrics_eu))

    def test_sync_version_conflict(self):
        """Test that writing an incorrect version (conflict) fails with 409."""
        context = {"data_residency": "US", "write_region": "us-east-1"}
        
        # 1. First write successful (v1)
        sync_event_v1 = {
            "residency_context": context,
            "body": json.dumps({"user_id": "usr_conflict", "profile_id": "p1", "version": 1})
        }
        res_v1 = sync_profile.lambda_handler(sync_event_v1, None)
        self.assertEqual(res_v1["statusCode"], 200)

        # 2. Second write with WRONG version (v1 again)
        res_conflict = sync_profile.lambda_handler(sync_event_v1, None)
        self.assertEqual(res_conflict["statusCode"], 409)

if __name__ == '__main__':
    unittest.main()
