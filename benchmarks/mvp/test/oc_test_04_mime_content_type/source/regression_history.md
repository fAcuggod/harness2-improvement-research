# Regression History: `mime_type.py`

## v1.1 Rollback Note
An earlier rewrite lowercased the entire header before parsing, corrupting
case-sensitive `boundary=` tokens in `multipart/form-data` payloads (`boundary="AbC123"`).
A second patch used `"json" in header.lower()` in `is_json_media_type`, which
falsely accepted `text/plain; note="application/json"` and `application/jsonp`.

Preserve parameter value casing and implement RFC 9110 quoted-string parsing.
