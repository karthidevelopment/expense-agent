"""Check the API key setup WITHOUT printing the key."""
import os

from app import llm

k = os.getenv("ANTHROPIC_API_KEY", "")
print("provider:", llm.PROVIDER)
print("length:", len(k))
print("starts with sk-ant-:", k.startswith("sk-ant-"))
print("has spaces or quotes:", any(c in k for c in " \"'"))

try:
    import anthropic
    model = anthropic.Anthropic().models.list().data[0].id
    print("KEY WORKS ✓  (first model:", model + ")")
except Exception as err:
    print("KEY FAILED ✗ ", type(err).__name__)