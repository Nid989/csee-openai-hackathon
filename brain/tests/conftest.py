import os

# Before ai.llm is imported: no Langfuse export and no real LLM calls in brain tests.
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["BRAIN_LLM"] = "off"
os.environ.pop("PET_REPLAY", None)
