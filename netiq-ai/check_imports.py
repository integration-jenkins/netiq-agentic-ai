import importlib

for m in ["numpy", "fitz", "pydantic_core", "httpx", "yaml", "onnxruntime", "tokenizers", "orjson"]:
    try:
        importlib.import_module(m)
        print(m, "OK")
    except Exception as e:
        print(m, "BLOCKED" if "Application Control" in str(e) else "ERROR: " + str(e)[:60])