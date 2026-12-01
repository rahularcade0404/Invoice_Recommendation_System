import os
import time
from urllib.error import URLError
from urllib.request import urlopen
import pytest


@pytest.fixture(scope="session")
def api_base_url() -> str:
	"""Return the API URL used by integration tests."""
	return os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


@pytest.fixture(scope="session")
def api_ready(api_base_url: str) -> str:
	"""Wait for the externally started API and return its base URL."""
	deadline = time.monotonic() + 120
	last_error = None

	while time.monotonic() < deadline:
		try:
			with urlopen(f"{api_base_url}/", timeout=3) as response:
				if 200 <= response.status < 500:
					return api_base_url
		except (OSError, URLError) as exc:
			last_error = exc
		time.sleep(1)

	pytest.fail("API did not become ready within 120 seconds at "f"{api_base_url!r}. Start the API and check its startup logs. "f"Last connection error: {last_error}")
