"""Example reporting queries produced by caller services."""

SAMPLE_CALLS = [
    ("users", ["id", "name"], None, None, None),
    ("users", ["u.created_at"], {"status": "active", "age": 30}, ("u.created_at", "desc"), 10),
]
