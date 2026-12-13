"""Where the runner sends /ask: a URL (the container) or an app in this process (dev, tests)."""


class InProcessTarget:
    def __init__(self, app):
        from fastapi.testclient import TestClient
        self.client = TestClient(app)

    def ask(self, key: str, question: str | None = None, raw: bytes | None = None):
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        if raw is not None:
            r = self.client.post("/ask", content=raw, headers=headers)
        else:
            r = self.client.post("/ask", json={"question": question}, headers=headers)
        return r.status_code, _json(r), {k.lower(): v for k, v in r.headers.items()}

    def health(self) -> bool:
        return self.client.get("/health").status_code == 200


class HttpTarget:
    def __init__(self, url: str, timeout: float = 180.0, session=None):
        import requests
        self.url, self.timeout = url.rstrip("/"), timeout
        self.session = session or requests.Session()

    def ask(self, key: str, question: str | None = None, raw: bytes | None = None):
        import json
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        data = raw if raw is not None else json.dumps({"question": question}).encode("utf-8")
        r = self.session.post(f"{self.url}/ask", data=data, headers=headers, timeout=self.timeout)
        return r.status_code, _json(r), {k.lower(): v for k, v in r.headers.items()}

    def health(self, timeout: float = 5.0) -> bool:
        """GET /health (unauthenticated) on a fresh connection: True only for HTTP 200."""
        import requests
        try:
            return requests.get(f"{self.url}/health", timeout=timeout).status_code == 200
        except requests.exceptions.RequestException:
            return False


def _json(response):
    try:
        return response.json()
    except ValueError:
        return None
