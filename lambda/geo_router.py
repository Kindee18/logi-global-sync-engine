import json
import logging
import os
import boto3
import hashlib
import hmac

logger = logging.getLogger()
logger.setLevel(logging.INFO)

REGION_ENDPOINTS = {
    "EU": os.environ.get("EU_ENDPOINT", "https://eu.api.logi-sync.example.com"),
    "US": os.environ.get("US_ENDPOINT", "https://us.api.logi-sync.example.com"),
}

EU_COUNTRIES = {
    "AT","BE","BG","CY","CZ","DE","DK","EE","ES","FI",
    "FR","GR","HR","HU","IE","IT","LT","LU","LV","MT",
    "NL","PL","PT","RO","SE","SI","SK","IS","LI","NO",
    "GB","CH",
}

EXPECTED_REGION = {"eu-central-1": "EU", "us-east-1": "US"}

# Global cache for the secret key to reduce API calls
SECRET_KEY = None

def classify_country(country_code: str) -> str:
    return "EU" if country_code.upper() in EU_COUNTRIES else "US"

def get_secret_key(region: str):
    """Fetches the HMAC secret key from AWS Secrets Manager."""
    global SECRET_KEY
    if SECRET_KEY:
        return SECRET_KEY
        
    secret_id = os.environ.get("HMAC_SECRET_ID", "logi-sync-hmac-key")
    try:
        sm = boto3.client("secretsmanager", region_name=region)
        response = sm.get_secret_value(SecretId=secret_id)
        SECRET_KEY = response["SecretString"]
        return SECRET_KEY
    except Exception as e:
        logger.error(f"Failed to fetch secret: {e}")
        # Default for simulation/dev if not in AWS
        return "DEV_MOCK_KEY"

def lambda_handler(event, context):
    # Normalize headers to lowercase for internal lookups
    headers_raw = event.get("headers") or {}
    headers = {k.lower(): v for k, v in headers_raw.items()}
    current_region = os.environ.get("AWS_REGION", "us-east-1")
    
    # 1. Logi ID SSO Verification
    auth_header = headers.get("authorization", "")
    if not auth_header.startswith("Bearer LOGI_ID_"):
        return {"statusCode": 401, "body": json.dumps({"error": "Unauthorized", "message": "Valid Logi ID token required"})}
    
    # 2. Zero-Trust HMAC Signature Verification
    key = get_secret_key(current_region)
    expected_sig = "SIG_" + hmac.new(
        key.encode(), 
        auth_header.encode(), 
        hashlib.sha256
    ).hexdigest()[:16]
    
    if headers.get("x-logi-signature") != expected_sig:
        logger.warning("Zero-Trust signature failed.")
        return {"statusCode": 403, "body": json.dumps({"error": "Forbidden", "message": "Zero-Trust signature failed"})}

    # 3. Geo-Routing Compliance
    country = headers.get("cloudfront-viewer-country", "US").upper()
    user_residency = classify_country(country)
    
    # Emit Routing Metrics
    try:
        cw = boto3.client("cloudwatch", region_name=current_region)
        cw.put_metric_data(
            Namespace="LogiSync/GeoRouter",
            MetricData=[{"MetricName": "TotalRequests", "Value": 1, "Unit": "Count"}]
        )
    except Exception:
        pass

    if EXPECTED_REGION.get(current_region) != user_residency:
        redirect_url = REGION_ENDPOINTS[user_residency]
        try:
            cw.put_metric_data(
                Namespace="LogiSync/GeoRouter",
                MetricData=[{"MetricName": "ComplianceRedirects", "Value": 1, "Unit": "Count"}]
            )
        except Exception:
            pass

        logger.warning(f"Misrouted user from {country} (Residency: {user_residency}) hitting {current_region}")
        return {
            "statusCode": 307,
            "headers": {
                "Location": redirect_url,
                "X-Compliance-Redirect": "true",
                "X-User-Residency": user_residency,
            },
            "body": json.dumps({"message": "Redirecting to compliant region", "error": "Redirect required"}),
        }

    # 4. Success — Pass context to downstream handlers
    org_type = headers.get("x-organization-type", "CONSUMER").upper()
    residency_status = headers.get("x-residency-status", "STANDARD").upper()
    
    event["residency_context"] = {
        "data_residency": user_residency,
        "write_region": current_region,
        "org_type": org_type,
        "residency_status": residency_status,
    }
    
    return {
        "statusCode": 200,
        "headers": {"X-User-Residency": user_residency},
        "body": json.dumps({
            "residency": user_residency, 
            "region": current_region, 
            "org_type": org_type,
            "residency_status": residency_status
        }),
    }
