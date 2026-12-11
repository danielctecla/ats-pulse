locals {
  src_dir = "${path.module}/../../src"

  # Keyed by a hash so the addresses stay out of plan output, and removing one
  # doesn't re-create (and un-verify) the others.
  subscribers = { for e in regexall("[^\\s,]+", var.subscriber_emails) : substr(sha256(lower(e)), 0, 16) => e }

  # Identity ARNs embed the email address, so mark them sensitive: anything
  # built from them (the Lambda policy) is then hidden in plan output.
  ses_identity_arns = sensitive(concat(
    [aws_sesv2_email_identity.notification.arn],
    [for identity in aws_sesv2_email_identity.subscriber : identity.arn],
  ))
}
