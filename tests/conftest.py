import os,tempfile
from pathlib import Path
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'test.db')
os.environ['JWT_SECRET']='test-only-long-random-looking-secret-01234567890'
os.environ.pop('LLM_API_KEY',None)
import pytest
from fastapi.testclient import TestClient
from backend.main import app
@pytest.fixture(scope='session')
def client():
    with TestClient(app) as c:yield c
