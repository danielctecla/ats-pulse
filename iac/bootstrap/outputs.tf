# Both contain the account ID: store them as GitHub secrets, not in the repo.

output "deploy_role_arn" {
  description = "Role for the AWS_DEPLOY_ROLE_ARN secret."
  value       = aws_iam_role.deploy.arn
}

output "state_bucket" {
  description = "Bucket for the TF_STATE_BUCKET secret and the TF_STATE_BUCKET line in .env."
  value       = aws_s3_bucket.state.bucket
}
