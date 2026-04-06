import json
import logging
import os
import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Region → endpoint mapping
REGION_ENDPOINTS = {
    "EU": os.environ.get("EU_ENDPOINT", "https://eu.api.logi-sync.example.com"),
    "US": os.environ.get("US_ENDPOINT", "https://us.api.logi-sync.example.com"),
}

# ISO country codes considered EU for GDPR purposes
EU_COUNTRIES = {
    "AT","BE","BG","CY","CZ","DE","DK","EE","ES","FI",
    "FR","GR","HR","HU","IE","IT","LT","LU","LV","MT",
    "NL","PL","PT","RO","SE","SI","SK","IS","LI","NO",
}

CURRENT_REGION = os.environ.get("AWS_REGION", "us-east-1")
EXPECTED_REGION = {"eu-central-1": "EU", "us-east-1": "US"}


def classify_country(country_code: str) -> str:
    return "EU" if country_code.upper() in EU_COUNTRIES else "US"


def is_misrouted(user_residency: str) -> bool:
    expected = EXPECTED_REGION.get(CURRENT_REGION)
    return expected != user_residency


def lambda_handler(event, context):
    headers = event.get("headers") or {}
    country = headers.get("CloudFront-Viewer-Country", "US").upper()
    user_residency = classify_country(country)

    if is_misrouted(user_residency):
        redirect_url = REGION_ENDPOINTS[user_residency]

        logger.warning(json.dumps({
            "event":          "COMPLIANCE_MISROUTE",
            "country":        country,
            "user_residency": user_residency,
            "current_region": CURRENT_REGION,
            "redirect_to":    redirect_url,
        }))

        return {
            "statusCode": 307,
            "headers": {
                "Location":                redirect_url,
                "X-Compliance-Redirect":   "true",
                "X-User-Residency":        user_residency,
            },
            "body": json.dumps({"message": "Redirecting to compliant region"}),
        }

    logger.info(json.dumps({
        "event":          "REQUEST_ROUTED",
        "country":        country,
        "user_residency": user_residency,
        "current_region": CURRENT_REGION,
    }))

    # Pass through — attach residency context for downstream DynamoDB writes
    event["residency_context"] = {
        "data_residency":  user_residency,
        "write_region":    CURRENT_REGION,
    }
    return {
        "statusCode": 200,
        "headers": {"X-User-Residency": user_residency},
        "body": json.dumps({"residency": user_residency, "region": CURRENT_REGION}),
    }
