# DynamoDB Global Table — primary created in us-east-1, replicated to eu-central-1
resource "aws_dynamodb_table" "hardware_profiles" {
  provider         = aws.us_east
  name             = "logi-hardware-profiles"
  billing_mode     = "PAY_PER_REQUEST"
  hash_key         = "user_id"
  range_key        = "profile_id"
  stream_enabled   = true
  stream_view_type = "NEW_AND_OLD_IMAGES"

  attribute {
    name = "user_id"
    type = "S"
  }

  attribute {
    name = "profile_id"
    type = "S"
  }

  # data_residency (EU | US) stored as item attribute — not a key
  # GSI for residency-based queries
  global_secondary_index {
    name            = "residency-index"
    hash_key        = "data_residency"
    projection_type = "ALL"
  }

  attribute {
    name = "data_residency"
    type = "S"
  }

  replica {
    region_name = "eu-central-1"
  }

  point_in_time_recovery { enabled = true }

  server_side_encryption { enabled = true }

  tags = {
    Project     = "logi-global-sync"
    Compliance  = "GDPR"
  }
}

output "table_name" { value = aws_dynamodb_table.hardware_profiles.name }
output "table_arn"  { value = aws_dynamodb_table.hardware_profiles.arn }
