variable "domain_name" {
  description = "Root domain, e.g. logi-sync.example.com"
  type        = string
}

variable "us_endpoint" {
  description = "ALB or API GW endpoint in us-east-1"
  type        = string
}

variable "eu_endpoint" {
  description = "ALB or API GW endpoint in eu-central-1"
  type        = string
}

# Hosted zone (assumed pre-existing or imported)
data "aws_route53_zone" "main" {
  name         = var.domain_name
  private_zone = false
}

# Health checks
resource "aws_route53_health_check" "us" {
  fqdn              = var.us_endpoint
  port              = 443
  type              = "HTTPS"
  resource_path     = "/health"
  failure_threshold = 3
  request_interval  = 30
  tags              = { Name = "logi-hc-us" }
}

resource "aws_route53_health_check" "eu" {
  fqdn              = var.eu_endpoint
  port              = 443
  type              = "HTTPS"
  resource_path     = "/health"
  failure_threshold = 3
  request_interval  = 30
  tags              = { Name = "logi-hc-eu" }
}

# Geolocation routing — EU continent → Frankfurt
resource "aws_route53_record" "eu" {
  zone_id        = data.aws_route53_zone.main.zone_id
  name           = "api.${var.domain_name}"
  type           = "CNAME"
  ttl            = 60
  set_identifier = "eu-central"
  records        = [var.eu_endpoint]
  health_check_id = aws_route53_health_check.eu.id

  geolocation_routing_policy {
    continent = "EU"
  }
}

# Geolocation routing — NA → Virginia
resource "aws_route53_record" "us" {
  zone_id        = data.aws_route53_zone.main.zone_id
  name           = "api.${var.domain_name}"
  type           = "CNAME"
  ttl            = 60
  set_identifier = "us-east"
  records        = [var.us_endpoint]
  health_check_id = aws_route53_health_check.us.id

  geolocation_routing_policy {
    continent = "NA"
  }
}

# Default fallback → US
resource "aws_route53_record" "default" {
  zone_id        = data.aws_route53_zone.main.zone_id
  name           = "api.${var.domain_name}"
  type           = "CNAME"
  ttl            = 60
  set_identifier = "default"
  records        = [var.us_endpoint]
  health_check_id = aws_route53_health_check.us.id

  geolocation_routing_policy {
    country = "*"
  }
}
