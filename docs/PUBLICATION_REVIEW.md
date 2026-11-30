# Public export review

## Scope

The original private research repository is preserved as a private archive.
The public export retains the application, deterministic synthetic demo and
all imported development branches. The review covers the entire reachable Git
history, not only main: 456 original commits and 5,343 reachable file objects.
There were no tracked real `.env` files, private key files, database snapshots
or document archives in the inspected history; environment example templates
are kept with nonsecret placeholders.

## Sanitization

Credential-like configuration values were removed from all historical blobs,
including old environment templates and key examples in the guide. They were
not tested against any provider or deployment. Three non-example content email
addresses were replaced with distinct fictional addresses. Five private commit
email identities were changed to non-personal noreply addresses while author
names were preserved. No customer database, user contacts or provider keys are
needed by the standalone demo.

Gitleaks v8.30.1 was run with default detectors and inline suppression disabled.
After replacing the configuration examples, the remaining default-detector
alerts were reviewed: two nonsecret authentication fixtures and two identifier-
only function-call lines, appearing in nine historical versions. The checked-in
`.gitleaks.toml` allows only those exact nonsecret values or keyword expressions in their exact files. It does not
exclude environment templates or credentials by path. The reviewed history and
publication tree have no unresolved findings under that configuration.

Automated checks also searched text for non-example email addresses, phone
fields and private filesystem roots. The original external app recording was
not publicly accessible and is not embedded in the current export README. This
review does not certify external attachments or a deployed instance.

## Validation and limits

The standalone demo and its unittest suite run locally without credentials,
external APIs, database migrations or paid services. The public-only demo
workflow uses pinned GitHub actions, read-only permissions, no artifact uploads
and a five-minute timeout. Full application CI remains manual and is not run
for this publication. No live LLM, Mapbox, production database or deployment was
contacted. Automated scanning cannot establish that every possible kind of
sensitive information is absent.

If an old template credential was ever used by a live deployment, rotate it
there. Removing it from published history does not revoke a deployed credential.

To repeat the scan, use Gitleaks with the checked-in configuration, default
detectors extended, `--ignore-gitleaks-allow` and `--redact=100`. Keep detailed
scanner reports and original-value replacement maps private.
