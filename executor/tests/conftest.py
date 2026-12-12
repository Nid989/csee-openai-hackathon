import os

# Executor tests never call a real model; tests that exercise decide() inject a stub.
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["BRAIN_LLM"] = "off"
