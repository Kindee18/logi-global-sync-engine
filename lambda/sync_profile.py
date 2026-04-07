import json
import logging
import os
import boto3
import uuid
from datetime import datetime

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE_NAME = os.environ.get("DYNAMODB_TABLE", "logi-hardware-profiles")
QUEUE_TABLE = os.environ.get("SYNC_QUEUE_TABLE", "logi-sync-queue")
SOVEREIGN_TABLE = os.environ.get("SOVEREIGN_TABLE", "logi-sovereign-profiles")

def get_db_client(region: str):
    """Initializes a DynamoDB client. Handles local endpoint if provided."""
    endpoint = os.environ.get("DYNAMODB_ENDPOINT_URL")
    if endpoint:
        return boto3.client("dynamodb", region_name=region, endpoint_url=endpoint)
    return boto3.client("dynamodb", region_name=region)

def save_to_queue(item, region):
    """Saves a failed sync attempt to a failover queue for later retry."""
    dynamodb = get_db_client(region)
    queue_id = str(uuid.uuid4())
    queue_item = {
        "queue_id": {"S": queue_id},
        "payload": {"S": json.dumps(item)},
        "timestamp": {"S": datetime.utcnow().isoformat() + "Z"}
    }
    dynamodb.put_item(TableName=QUEUE_TABLE, Item=queue_item)
    logger.info(f"Sync saved to failover queue: {queue_id}")

def lambda_handler(event, context):
    """
    Handles hardware profile synchronization requests with GDPR compliance,
    conflict resolution, and enterprise privacy filtering.
    """
    try:
        residency_context = event.get("residency_context")
        if not residency_context:
            logger.error("Missing residency_context. Request must pass through geo_router.")
            return {"statusCode": 400, "body": json.dumps({"error": "Missing residency_context"})}
            
        data_residency = residency_context.get("data_residency")
        write_region = residency_context.get("write_region")
        org_type = residency_context.get("org_type", "CONSUMER")
        residency_status = residency_context.get("residency_status", "STANDARD")
        
        # Parse body
        body = event.get("body", "{}")
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except json.JSONDecodeError:
                return {"statusCode": 400, "body": json.dumps({"error": "Invalid JSON body"})}
                
        user_id = body.get("user_id")
        profile_id = body.get("profile_id")
        provided_version = body.get("version", 1)
        
        if not user_id or not profile_id:
            return {"statusCode": 400, "body": json.dumps({"error": "user_id and profile_id are required"})}

        dynamodb = get_db_client(write_region)
        sync_id = str(uuid.uuid4())

        # Enterprise Privacy Filter
        macros = body.get("macros", {})
        if org_type == "ENTERPRISE":
            logger.info("Applying Enterprise Privacy Filter: Redacting macros.")
            macros = {"REDACTED": "Privacy policy prohibits cloud-sync for enterprise macros"}
        
        item = {
            "user_id": {"S": user_id},
            "profile_id": {"S": profile_id},
            "data_residency": {"S": data_residency},
            "sync_id": {"S": sync_id},
            "version": {"N": str(provided_version)},
            "compliance_verified": {"BOOL": True},
            "routing_region": {"S": write_region},
            "macros": {"S": json.dumps(macros)},
            "lighting": {"S": json.dumps(body.get("lighting", {}))},
            "settings": {"S": json.dumps(body.get("settings", {}))},
            "updated_at": {"S": datetime.utcnow().isoformat() + "Z"}
        }

        # Select target table based on residency silo
        target_table = TABLE_NAME
        if residency_status == "SOVEREIGN":
            logger.info(f"Applying Sovereign Silo for user {user_id}")
            target_table = SOVEREIGN_TABLE

        # Optimistic Locking / Conditional Write
        try:
            if provided_version == 1:
                dynamodb.put_item(
                    TableName=target_table, 
                    Item=item,
                    ConditionExpression="attribute_not_exists(user_id)"
                )
            else:
                dynamodb.put_item(
                    TableName=target_table, 
                    Item=item,
                    ConditionExpression="attribute_exists(user_id) AND version = :prev_v",
                    ExpressionAttributeValues={":prev_v": {"N": str(provided_version - 1)}}
                )
        except dynamodb.exceptions.ConditionalCheckFailedException:
            return {
                "statusCode": 409, 
                "body": json.dumps({
                    "error": "Conflict", 
                    "message": "Version mismatch. Local profile is out of sync."
                })
            }
        
        # Emit Monitoring Metrics (simulated via Boto3)
        try:
            cw = boto3.client("cloudwatch", region_name=write_region)
            lighting = body.get("lighting", {})
            cw.put_metric_data(
                Namespace="LogiSync/SyncEngine",
                MetricData=[
                    {"MetricName": "ProfileSyncSuccess", "Value": 1, "Unit": "Count"},
                    {"MetricName": "LightsyncBrightness", "Value": float(lighting.get("brightness", 100)), "Unit": "None"},
                ]
            )
        except Exception:
            pass # Monitoring failures should not break the sync flow
        
        return {"statusCode": 200, "body": json.dumps({"message": "Profile synchronized successfully", "sync_id": sync_id})}
        
    except Exception as e:
        logger.error(f"Error syncing profile: {str(e)}")
        # Failover to queue if table is unreachable
        try:
            if 'item' in locals():
                save_to_queue(item, write_region)
                return {"statusCode": 202, "body": json.dumps({"message": "Service degraded. Sync queued for retry."})}
        except Exception:
            pass
            
        return {"statusCode": 500, "body": json.dumps({"error": "Internal server error"})}
