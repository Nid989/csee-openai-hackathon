import os

# Before ai.llm is imported: no Langfuse export and no real LLM calls in brain tests.
os.environ["LANGFUSE_SECRET_KEY"] = ""
os.environ["BRAIN_LLM"] = "off"
os.environ.pop("PET_REPLAY", None)
# T0032: these tests cover the learned-routine offers, which the brain now keeps off by default.
os.environ.setdefault("PET_LEARNING", "1")
