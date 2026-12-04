# Disabled n8n imports

This directory contains deployment copies of the Hooklight workflows with
`active` forced to `false`. Import and configure credentials before activating
any workflow. The source JSON files in the parent directory remain unchanged.

`Workflow 5L - Hooklight LOCAL Mailpit Capture TEST.json` is LOCAL-only. It has
no automatic trigger, captures one due email in Mailpit, and must never replace
or activate the production Mailgun workflow.

`Workflow 8 - Authorized Recipient Draft Generation TEMPLATE.json` reads the
normalized recipients created from the institutional intake. It supports
individual accounts and shared mailboxes, stays manual/inactive, and preserves
shared-mailbox identity at address/process level.
