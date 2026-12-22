"""Sample valid JWT header/claims fixtures."""

SAMPLE_HEADER = {"alg": "RS256", "typ": "JWT"}
SAMPLE_CLAIMS = {
    "iss": "auth.acme",
    "aud": "api",
    "exp": 2000,
    "sub": "u1",
    "roles": ["reader"],
}
