data "aws_caller_identity" "current" {}

# The GitHub OIDC provider is one per account and may already be shared with
# other projects, so it is looked up, not managed here.
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

locals {
  account = data.aws_caller_identity.current.account_id
  arn     = { for svc in ["lambda", "dynamodb", "logs", "sns", "cloudwatch", "scheduler", "ses"] : svc => "arn:aws:${svc}:${var.aws_region}:${local.account}" }
  name    = var.project_name
}

# 1. State bucket. The account ID makes the name globally unique; it is passed
#    to `terraform init` as -backend-config, so it is never committed.
resource "aws_s3_bucket" "state" {
  bucket = "${local.name}-tfstate-${local.account}"
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket = aws_s3_bucket.state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# 2. Role GitHub Actions assumes, only from a push to main of this repository
#    (pull requests and forks get no AWS access).
resource "aws_iam_role" "deploy" {
  name = "${local.name}-github-deploy"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = data.aws_iam_openid_connect_provider.github.arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = "${var.github_subject_prefix}:ref:refs/heads/main"
        }
      }
    }]
  })
}

# 3. What iac/env manages, by name, and nothing else. It can change the stack's
#    own IAM roles, so whoever can push to main controls what those roles can do.
resource "aws_iam_role_policy" "deploy" {
  name = "${local.name}-github-deploy"
  role = aws_iam_role.deploy.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "StateBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [aws_s3_bucket.state.arn]
      },
      {
        Sid      = "StateObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = ["${aws_s3_bucket.state.arn}/${local.name}/*"]
      },
      {
        Sid    = "StackResources"
        Effect = "Allow"
        Action = [
          "lambda:*", "dynamodb:*", "logs:*", "sns:*",
          "cloudwatch:*", "scheduler:*", "ses:*",
        ]
        Resource = [
          "${local.arn.lambda}:function:${local.name}",
          "${local.arn.lambda}:function:${local.name}:*",
          "${local.arn.dynamodb}:table/${local.name}",
          "${local.arn.logs}:log-group:/aws/lambda/${local.name}",
          "${local.arn.logs}:log-group:/aws/lambda/${local.name}:*",
          "${local.arn.sns}:${local.name}-alarms",
          "${local.arn.sns}:${local.name}-alarms:*",
          "${local.arn.cloudwatch}:alarm:${local.name}-lambda-errors",
          "${local.arn.scheduler}:schedule/default/${local.name}",
          # Any email identity: subscribers come and go without re-applying this
          "${local.arn.ses}:identity/*",
        ]
      },
      {
        Sid    = "StackRoles"
        Effect = "Allow"
        Action = ["iam:*"]
        Resource = [
          "arn:aws:iam::${local.account}:role/${local.name}-lambda",
          "arn:aws:iam::${local.account}:role/${local.name}-scheduler",
        ]
      },
      {
        Sid      = "ListCallsWithoutResourceScope"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogGroups", "cloudwatch:DescribeAlarms", "sns:GetSubscriptionAttributes"]
        Resource = ["*"]
      },
    ]
  })
}
