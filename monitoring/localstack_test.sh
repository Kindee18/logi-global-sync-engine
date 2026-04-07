#!/usr/bin/env bash
# LocalStack integration test for Logi-Global Sync Engine (free tier)
# Tests: DynamoDB table creation, CRUD, GSI query, Lambda deploy + invoke
# Requires: Docker running, localstack + awscli-local installed

set -euo pipefail

ENDPOINT="http://localhost:4566"
TABLE="logi-hardware-profiles"
FUNCTION="logi-geo-router"
REGION="us-east-1"

alias aws="awslocal --endpoint-url=$ENDPOINT"

echo "==> Starting LocalStack..."
localstack start -d
echo "Waiting for LocalStack to be ready..."
localstack wait -t 60
echo "LocalStack ready."

echo ""
echo "==> [1] Creating DynamoDB table..."
awslocal dynamodb create-table \
  --table-name "$TABLE" \
  --attribute-definitions \
    AttributeName=user_id,AttributeType=S \
    AttributeName=profile_id,AttributeType=S \
    AttributeName=data_residency,AttributeType=S \
  --key-schema \
    AttributeName=user_id,KeyType=HASH \
    AttributeName=profile_id,KeyType=RANGE \
  --global-secondary-indexes '[{
    "IndexName": "residency-index",
    "KeySchema": [{"AttributeName":"data_residency","KeyType":"HASH"}],
    "Projection": {"ProjectionType":"ALL"},
    "ProvisionedThroughput": {"ReadCapacityUnits":5,"WriteCapacityUnits":5}
  }]' \
  --provisioned-throughput ReadCapacityUnits=5,WriteCapacityUnits=5 \
  --region "$REGION"
echo "Table created."

echo ""
echo "==> [2] Writing EU hardware profile..."
awslocal dynamodb put-item \
  --table-name "$TABLE" \
  --item '{
    "user_id":        {"S": "usr_eu_001"},
    "profile_id":     {"S": "profile_001"},
    "data_residency": {"S": "EU"},
    "macros":         {"S": "{\"key1\": \"action1\"}"},
    "lighting":       {"S": "{\"zone\": \"blue\", \"brightness\": 70}"},
    "settings":       {"S": "{\"dpi\": 800, \"polling_rate\": 500}"},
    "updated_at":     {"S": "2026-04-06T00:00:00Z"}
  }' \
  --region "$REGION"
echo "EU profile written."

echo ""
echo "==> [3] Writing US hardware profile..."
awslocal dynamodb put-item \
  --table-name "$TABLE" \
  --item '{
    "user_id":        {"S": "usr_us_001"},
    "profile_id":     {"S": "profile_001"},
    "data_residency": {"S": "US"},
    "macros":         {"S": "{\"key1\": \"macro_a\"}"},
    "lighting":       {"S": "{\"zone\": \"red\", \"brightness\": 90}"},
    "settings":       {"S": "{\"dpi\": 1600, \"polling_rate\": 1000}"},
    "updated_at":     {"S": "2026-04-06T00:00:00Z"}
  }' \
  --region "$REGION"
echo "US profile written."

echo ""
echo "==> [4] Reading EU profile back..."
awslocal dynamodb get-item \
  --table-name "$TABLE" \
  --key '{"user_id": {"S": "usr_eu_001"}, "profile_id": {"S": "profile_001"}}' \
  --region "$REGION" | python3 -c "
import json, sys
item = json.load(sys.stdin).get('Item', {})
print(f'  user_id:        {item[\"user_id\"][\"S\"]}')
print(f'  data_residency: {item[\"data_residency\"][\"S\"]}')
print(f'  settings:       {item[\"settings\"][\"S\"]}')
"

echo ""
echo "==> [5] Querying GSI for all EU profiles..."
awslocal dynamodb query \
  --table-name "$TABLE" \
  --index-name "residency-index" \
  --key-condition-expression "data_residency = :r" \
  --expression-attribute-values '{":r": {"S": "EU"}}' \
  --region "$REGION" | python3 -c "
import json, sys
data = json.load(sys.stdin)
print(f'  EU profiles found: {data[\"Count\"]}')
for item in data['Items']:
    print(f'  - {item[\"user_id\"][\"S\"]} / {item[\"profile_id\"][\"S\"]}')
"

echo ""
echo "==> [6] Deploying Lambda (geo_router)..."
cd "$(dirname "$0")/../lambda"
zip -q geo_router.zip geo_router.py
awslocal lambda create-function \
  --function-name "$FUNCTION" \
  --runtime python3.12 \
  --handler geo_router.lambda_handler \
  --role arn:aws:iam::000000000000:role/lambda-role \
  --zip-file fileb://geo_router.zip \
  --environment "Variables={AWS_REGION=us-east-1,EU_ENDPOINT=http://localhost:4566/eu,US_ENDPOINT=http://localhost:4566/us}" \
  --region "$REGION"
echo "Lambda deployed."

echo ""
echo "==> [7] Invoking Lambda — EU user in wrong region (expect 307)..."
awslocal lambda invoke \
  --function-name "$FUNCTION" \
  --payload '{"headers": {"CloudFront-Viewer-Country": "DE"}}' \
  --region "$REGION" \
  /tmp/lambda_out.json > /dev/null
python3 -c "
import json
r = json.load(open('/tmp/lambda_out.json'))
print(f'  statusCode: {r[\"statusCode\"]}')
print(f'  Location:   {r[\"headers\"].get(\"Location\", \"N/A\")}')
assert r['statusCode'] == 307, 'Expected 307 redirect for EU user in US region'
print('  PASS')
"

echo ""
echo "==> [8] Invoking Lambda — US user in correct region (expect 200)..."
awslocal lambda invoke \
  --function-name "$FUNCTION" \
  --payload '{"headers": {"CloudFront-Viewer-Country": "US"}}' \
  --region "$REGION" \
  /tmp/lambda_out.json > /dev/null
python3 -c "
import json
r = json.load(open('/tmp/lambda_out.json'))
print(f'  statusCode: {r[\"statusCode\"]}')
assert r['statusCode'] == 200, 'Expected 200 for US user in US region'
print('  PASS')
"

echo ""
echo "==> [9] Invoking Lambda — UK user (GB) in US region (expect 307)..."
awslocal lambda invoke \
  --function-name "$FUNCTION" \
  --payload '{"headers": {"CloudFront-Viewer-Country": "GB"}}' \
  --region "$REGION" \
  /tmp/lambda_out_gb.json > /dev/null
python3 -c "
import json
r = json.load(open('/tmp/lambda_out_gb.json'))
print(f'  statusCode: {r[\"statusCode\"]}')
assert r['statusCode'] == 307, 'Expected 307 for GB user in US region'
print('  PASS')
"

echo ""
echo "==> [10] Invoking Lambda — Swiss user (CH) in US region (expect 307)..."
awslocal lambda invoke \
  --function-name "$FUNCTION" \
  --payload '{"headers": {"CloudFront-Viewer-Country": "CH"}}' \
  --region "$REGION" \
  /tmp/lambda_out_ch.json > /dev/null
python3 -c "
import json
r = json.load(open('/tmp/lambda_out_ch.json'))
print(f'  statusCode: {r[\"statusCode\"]}')
assert r['statusCode'] == 307, 'Expected 307 for CH user in US region'
print('  PASS')
"

echo ""
echo "==> [11] Deploying Lambda (sync_profile)..."
cd "$(dirname "$0")/../lambda"
zip -q sync_profile.zip sync_profile.py
awslocal lambda create-function \
  --function-name "logi-sync-profile" \
  --runtime python3.12 \
  --handler sync_profile.lambda_handler \
  --role arn:aws:iam::000000000000:role/lambda-role \
  --zip-file fileb://sync_profile.zip \
  --environment "Variables={DYNAMODB_TABLE=$TABLE}" \
  --region "$REGION"
echo "sync_profile deployed."

echo ""
echo "==> [12] Invoking sync_profile Lambda..."
awslocal lambda invoke \
  --function-name "logi-sync-profile" \
  --payload '{
    "residency_context": {"data_residency": "EU", "write_region": "us-east-1"},
    "body": {
      "user_id": "usr_gb_123",
      "profile_id": "profile_999",
      "macros": {"key1": "macro_gb"},
      "lighting": {"zone": "green", "brightness": 100},
      "settings": {"dpi": 2400, "polling_rate": 1000}
    }
  }' \
  --region "$REGION" \
  /tmp/sync_profile_out.json > /dev/null
python3 -c "
import json
r = json.load(open('/tmp/sync_profile_out.json'))
print(f'  statusCode: {r[\"statusCode\"]}')
assert r['statusCode'] == 200, 'Expected 200 for sync_profile invocation'
print('  PASS')
"

echo ""
echo "==> [13] Verifying sync_profile write in DynamoDB..."
awslocal dynamodb get-item \
  --table-name "$TABLE" \
  --key '{"user_id": {"S": "usr_gb_123"}, "profile_id": {"S": "profile_999"}}' \
  --region "$REGION" | python3 -c "
import json, sys
data = json.load(sys.stdin)
assert 'Item' in data, 'Profile not found in DynamoDB'
item = data['Item']
print(f'  user_id:        {item[\"user_id\"][\"S\"]}')
print(f'  data_residency: {item[\"data_residency\"][\"S\"]}')
print(f'  PASS')
"

echo ""
echo "==> All tests passed."
echo ""
echo "NOTE: Cross-region DynamoDB replication and Route 53 geolocation"
echo "      require LocalStack Pro. These tests cover free-tier services."
echo ""
echo "==> Stopping LocalStack..."
localstack stop
