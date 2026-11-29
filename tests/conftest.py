import os
from urllib.parse import urlparse, urlunparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.main import app
from app.services import fx


def get_test_database_url() -> str:
    if explicit := os.getenv("TEST_DATABASE_URL"):
        return explicit
    base_url = os.environ["DATABASE_URL"]
    parsed = urlparse(base_url)
    if parsed.path.endswith("_test"):
        return base_url
    return urlunparse(parsed._replace(path=f"{parsed.path}_test"))


test_engine = create_engine(get_test_database_url())
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    fx._rate_cache.clear()
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture()
def client():
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()