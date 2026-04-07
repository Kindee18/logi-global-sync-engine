import sys
import os
import json
import importlib
from flask import Flask, request, jsonify
from unittest.mock import patch, MagicMock
import boto3

# Add lambda directory to path to import our handlers
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../lambda'))

import geo_router
import sync_profile

# Force reload to ensure latest changes are applied
importlib.reload(geo_router)
importlib.reload(sync_profile)

app = Flask(__name__)

# Mock the environment to point to DynamoDB Local
os.environ['DYNAMODB_ENDPOINT_URL'] = 'http://localhost:8000'
os.environ['AWS_ACCESS_KEY_ID'] = 'dummy'
os.environ['AWS_SECRET_ACCESS_KEY'] = 'dummy'
os.environ['AWS_REGION'] = 'us-east-1' # Default mock region

@app.route('/sync', methods=['POST'])
def sync_endpoint():
    # Use patch context to intercept all boto3.client calls within the handler's execution
    with patch('boto3.client') as mock_boto:
        def side_effect(service, *args, **kwargs):
            if service == 'cloudwatch':
                return MagicMock()
            # For DynamoDB, use the local endpoint
            return boto3.session.Session().client(
                service, 
                endpoint_url=os.environ['DYNAMODB_ENDPOINT_URL'], 
                region_name=kwargs.get('region_name', 'us-east-1'),
                aws_access_key_id='dummy',
                aws_secret_access_key='dummy'
            )
        mock_boto.side_effect = side_effect
        
        # 1. Build the APIGW-like event for the geo_router
        # request.headers is case-insensitive, but converting to dict makes it case-sensitive
        headers = {k: v for k, v in request.headers.items()}
        
        # Check case-insensitively
        has_geo = any(k.lower() == 'cloudfront-viewer-country' for k in headers.keys())
        if not has_geo:
            headers['CloudFront-Viewer-Country'] = 'US'
            
        router_event = {
            "headers": headers
        }
        
        # Simulate hitting the router
        router_response = geo_router.lambda_handler(router_event, None)
        
        # If a redirect happens, return it directly to the user
        if router_response.get('statusCode') == 307:
            return jsonify({
                "error": "Redirect required",
                "redirect_url": router_response['headers'].get('Location', 'unknown'),
                "residency": router_response['headers'].get('X-User-Residency')
            }), 307
            
        # Handle 401/403 errors from geo_router
        if router_response.get('statusCode') in [401, 403]:
            return jsonify(json.loads(router_response['body'])), router_response['statusCode']

        # If successful (200), extract residency context
        if router_response.get('statusCode') == 200:
            body = json.loads(router_response['body'])
            residency_context = {
                "data_residency": body["residency"],
                "write_region": body["region"],
                "org_type": body.get("org_type", "CONSUMER"),
                "residency_status": body.get("residency_status", "STANDARD")
            }
            
            # 2. Invoke sync_profile with the context
            sync_event = {
                "residency_context": residency_context,
                "body": request.json
            }
            
            sync_response = sync_profile.lambda_handler(sync_event, None)
            
            # Return final response
            return jsonify(json.loads(sync_response['body'])), sync_response['statusCode']
            
        return jsonify({"error": "Unknown error in geo router"}), 500

if __name__ == '__main__':
    print("Starting Local Mock API on port 5000...")
    app.run(port=5000, debug=True, use_reloader=False)
