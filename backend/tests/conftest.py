"""Every test run uses a throw-away database, never the real qistpro.db."""
import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["DISABLE_SCHEDULER"] = "1"
