module "vpc_us" {
  source      = "./modules/vpc"
  vpc_cidr    = "10.0.0.0/16"
  region_name = "us-east-1"
  az_suffixes = ["a", "b"]

  providers = { aws = aws.us_east }
}

module "vpc_eu" {
  source      = "./modules/vpc"
  vpc_cidr    = "10.1.0.0/16"
  region_name = "eu-central-1"
  az_suffixes = ["a", "b"]

  providers = { aws = aws.eu_central }
}

# IAM role for Lambda (least-privilege)
resource "aws_iam_role" "lambda_exec" {
  name = "logi-lambda-exec"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "lambda_policy" {
  role = aws_iam_role.lambda_exec.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:UpdateItem"]
        Resource = "arn:aws:dynamodb:*:*:table/logi-hardware-profiles"
      }
    ]
  })
}

output "lambda_role_arn" { value = aws_iam_role.lambda_exec.arn }
output "vpc_us_id"       { value = module.vpc_us.vpc_id }
output "vpc_eu_id"       { value = module.vpc_eu.vpc_id }
