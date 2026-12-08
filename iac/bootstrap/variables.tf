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

variable "github_repo" {
  description = "owner/name of the repository whose main branch may deploy."
  type        = string
  default     = "danielctecla/ats-pulse"
}

variable "notification_email" {
  description = "Same address as iac/env, to scope the deploy role to that SES identity. Provide via TF_VAR_notification_email."
  type        = string
  sensitive   = true
}
