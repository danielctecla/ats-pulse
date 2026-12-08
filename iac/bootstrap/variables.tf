variable "aws_region" {
  description = "Region of the state bucket and of the deployed stack (iac/env)."
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Same project_name as iac/env: the deploy role is scoped to its resource names."
  type        = string
  default     = "ats-pulse"
}

variable "github_subject_prefix" {
  description = "OIDC subject prefix of the repository whose main branch may deploy, as GitHub sends it: `gh api repos/<owner>/<name>/actions/oidc/customization/sub` (sub_claim_prefix). This repo uses immutable subjects, which carry the owner and repo IDs so a recreated repo with the same name can't deploy."
  type        = string
  default     = "repo:danielctecla@94944243/ats-pulse@1467032820"
}

variable "notification_email" {
  description = "Same address as iac/env, to scope the deploy role to that SES identity. Provide via TF_VAR_notification_email."
  type        = string
  sensitive   = true
}
