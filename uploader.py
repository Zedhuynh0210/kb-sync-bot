from concurrent.futures import ThreadPoolExecutor, as_completed
# uploader.py
"""Upload các file Markdown lên Gemini File Search store qua API."""
import math
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai

load_dotenv()

STORE_DISPLAY_NAME = "optibot-kb"
ARTICLES_DIR = Path("articles")

# Chiến lược chunking (giải thích trong README)
MAX_TOKENS_PER_CHUNK = 500
MAX_OVERLAP_TOKENS = 50

client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or os.environ["API_KEY"])


def get_or_create_store():
    """Tìm store theo tên; chưa có thì tạo mới -> chạy lại nhiều lần không tạo trùng."""
    for store in client.file_search_stores.list():
        if store.display_name == STORE_DISPLAY_NAME:
            return store
    return client.file_search_stores.create(config={"display_name": STORE_DISPLAY_NAME})


def article_url(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines()[:5]:
        if line.startswith("Article URL:"):
            return line.split(":", 1)[1].strip()
    return path.name


def estimate_chunks(text: str) -> int:
    """Gemini không trả về số chunk, nên ước lượng: ~4 ký tự = 1 token."""
    tokens = max(1, len(text) // 4)
    if tokens <= MAX_TOKENS_PER_CHUNK:
        return 1
    step = MAX_TOKENS_PER_CHUNK - MAX_OVERLAP_TOKENS
    return 1 + math.ceil((tokens - MAX_TOKENS_PER_CHUNK) / step)


def list_documents(store) -> dict:
    """display_name (URL) -> document đang có trong store."""
    return {d.display_name: d for d in client.file_search_stores.documents.list(parent=store.name)}


def upload_file(store, path: Path, display_name: str, metadata: dict | None = None):
    config = {
        "display_name": display_name,
        "mime_type": "text/markdown",
        "chunking_config": {
            "white_space_config": {
                "max_tokens_per_chunk": MAX_TOKENS_PER_CHUNK,
                "max_overlap_tokens": MAX_OVERLAP_TOKENS,
            }
        },
    }
    if metadata:
        config["custom_metadata"] = [{"key": k, "string_value": v} for k, v in metadata.items()]
    return client.file_search_stores.upload_to_file_search_store(
        file=str(path), file_search_store_name=store.name, config=config
    )

MAX_WORKERS = 5  # số file gửi cùng lúc


def upload_and_wait(store, path: Path, url: str) -> int:
    """Gửi 1 file và chờ index xong; trả về số chunk ước lượng."""
    op = upload_file(store, path, url)
    while not op.done:
        time.sleep(2)
        op = client.operations.get(op)
    if getattr(op, "error", None):
        raise RuntimeError(f"{path.name}: {op.error}")
    return estimate_chunks(path.read_text(encoding="utf-8"))


def upload_all():
    store = get_or_create_store()
    existing = list_documents(store)
    print(f"Store: {store.name} (đang có {len(existing)} documents)")

    todo, skipped = [], 0
    for path in sorted(ARTICLES_DIR.glob("*.md")):
        url = article_url(path)
        if url in existing:
            skipped += 1
        else:
            todo.append((path, url))
    print(f"Cần upload {len(todo)} file, bỏ qua {skipped} file đã có")

    uploaded, failed, chunks = 0, 0, 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = [pool.submit(upload_and_wait, store, p, u) for p, u in todo]
        for f in as_completed(futures):
            try:
                chunks += f.result()
                uploaded += 1
            except Exception as e:
                failed += 1
                print("  LỖI:", e)
            if (uploaded + failed) % 25 == 0:
                print(f"  tiến độ: {uploaded + failed}/{len(todo)}")

    print(f"Uploaded {uploaded} files (~{chunks} chunks), skipped {skipped}, failed {failed}")
    print(f"Store now has {len(list_documents(store))} documents")
    return store


if __name__ == "__main__":
    upload_all()