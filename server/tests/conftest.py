import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Required settings must come from the environment; supply throwaway values for tests.
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("INTERNAL_API_KEY", "test-internal-key")
os.environ.setdefault("BASETEN_API_KEY", "test-baseten-key")
os.environ.setdefault("OPENAI_API_KEY", "test-openai-key")
os.environ.setdefault("SERPER_API_KEY", "test-serper-key")
os.environ.setdefault("DATABASE_URL", "sqlite://")

import database  # noqa: E402
import models  # noqa: E402,F401

database.Base.metadata.create_all(bind=database.engine)
