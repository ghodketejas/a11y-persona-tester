"""Pytest isolation that runs before application modules are imported.

`app.main` calls load_dotenv(..., override=False). If GEMINI_API_KEY is absent,
a developer .env can inject a real key into the test process. Setting an empty
value here blocks that injection for the whole suite.
"""
import os

# Empty string (not deleted): dotenv will not override this when override=False.
os.environ["GEMINI_API_KEY"] = ""
