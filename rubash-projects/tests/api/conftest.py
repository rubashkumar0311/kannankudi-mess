import pytest

@pytest.fixture(scope="session")
def client():
    """Create a test client for the FastAPI app."""
    from backend.main import app
    from fastapi.testclient import TestClient
    
    with TestClient(app) as test_client:
        yield test_client