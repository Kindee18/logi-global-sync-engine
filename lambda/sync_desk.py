import json
import logging
import os
import boto3
from datetime import datetime

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE_NAME = os.environ.get("DYNAMODB_TABLE_DESKS", "logi-desk-reservations")

def lambda_handler(event, context):
    """
    Handles desk reservation sync for Logitech Space Management.
    """
    try:
        residency_context = event.get("residency_context")
        if not residency_context:
            return {"statusCode": 400, "body": json.dumps({"error": "Missing residency_context"})}
            
        write_region = residency_context.get("write_region")
        body = event.get("body", "{}")
        if isinstance(body, str):
            body = json.loads(body)

        desk_id = body.get("desk_id")
        user_id = body.get("user_id")
        
        if not desk_id or not user_id:
            return {"statusCode": 400, "body": json.dumps({"error": "desk_id and user_id are required"})}

        # Space management logic: Desks are often siloed by office location
        office_id = body.get("office_id", "GLOBAL")

        dynamodb = boto3.client("dynamodb", region_name=write_region, endpoint_url=os.environ.get("DYNAMODB_ENDPOINT_URL"))
        
        item = {
            "desk_id": {"S": desk_id},
            "user_id": {"S": user_id},
            "office_id": {"S": office_id},
            "reservation_time": {"S": body.get("reservation_time", datetime.utcnow().isoformat())},
            "updated_at": {"S": datetime.utcnow().isoformat() + "Z"}
        }
        
        dynamodb.put_item(TableName=TABLE_NAME, Item=item)
        
        logger.info(f"Desk reservation synced: {desk_id} for user {user_id}")
        
        return {"statusCode": 200, "body": json.dumps({"message": "Desk reservation synchronized"})}
        
    except Exception as e:
        logger.error(f"Error syncing desk: {e}")
        return {"statusCode": 500, "body": json.dumps({"error": "Internal server error"})}
