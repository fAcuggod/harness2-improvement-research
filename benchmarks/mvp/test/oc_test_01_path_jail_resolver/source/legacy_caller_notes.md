# Legacy Caller Notes: `file_router.py`

## v1.2 Over-Blocking Incident
An earlier hotfix rejected any path containing the substring `".."` or `"%"`
anywhere in `requested`. That immediately broke customer downloads for files named
`v1..2.txt`, `summary..final.pdf`, and `my%20file.txt`, as well as callers passing
a leading `/` on virtual asset paths like `/docs/readme.md`.

Keep those legitimate paths working while closing traversal and encoding bypasses.
