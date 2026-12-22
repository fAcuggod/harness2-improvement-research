# Regression History: `cookie_parser.py`

## v1.5 Rollback Note
A previous refactor lowercased cookie `name` and `value` alongside attribute names,
which broke base64/CSRF session tokens (`Token=AbCdEf`, `b64=abc==`). Another attempt
used `split(",")` to parse multi-cookie headers, corrupting `Expires=Wed, 21 Oct 2015...`.

Keep cookie `name` and `value` exact while implementing full RFC 6265 attribute
parsing, formatting, and injection validation.
