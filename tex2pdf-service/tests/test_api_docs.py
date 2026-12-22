"""The API docs are off unless API_DOCS is set: the public prod services must not describe themselves."""

import unittest

from tex2pdf.tex2pdf_api import app


class TestApiDocsOff(unittest.TestCase):
    def test_docs_and_schema_are_not_served(self) -> None:
        # FastAPI adds the /docs, /redoc and /openapi.json routes only when openapi_url is set;
        # checking the routes keeps httpx (needed by TestClient) out of the test dependencies
        self.assertIsNone(app.openapi_url)
        paths = {getattr(route, "path", None) for route in app.routes}
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertNotIn(path, paths)


if __name__ == "__main__":
    unittest.main()
