# Used as both sender and recipient. AWS emails a verification link after the
# first apply, and sending fails until it is clicked. In the SES sandbox only
# verified addresses can receive mail, so subscribers are identities too.
resource "aws_sesv2_email_identity" "notification" {
  email_identity = var.notification_email
}

# Each subscriber gets a verification link too; their digest fails (and the
# crash alarm fires) until it is clicked.
resource "aws_sesv2_email_identity" "subscriber" {
  for_each       = toset(nonsensitive(keys(local.subscribers)))
  email_identity = local.subscribers[each.key]
}
