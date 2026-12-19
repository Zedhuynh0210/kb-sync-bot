# main.py
"""Daily job: scrape -> phát hiện thay đổi -> chỉ upload phần delta -> log số lượng."""
import hashlib
import json
import logging
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from scraper import OUT_DIR, scrape, slug_of
from uploader import MAX_WORKERS, client, estimate_chunks, get_or_create_store, upload_file

logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                    format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # tắt log từng HTTP request
log = logging.getLogger("optibot-job")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def store_index(store) -> dict:
    """URL -> danh sách document trong store."""
    index = defaultdict(list)
    for d in client.file_search_stores.documents.list(parent=store.name):
        index[d.display_name].append(d)
    return index


def doc_hash(doc):
    for m in doc.custom_metadata or []:
        if m.key == "content_hash":
            return m.string_value
    return None


def delete_docs(docs):
    for d in docs:
        client.file_search_stores.documents.delete(name=d.name, config={"force": True})


def _sync_once(store, path: Path, url: str, content_hash: str, old_docs: list) -> int:
    op = upload_file(store, path, url, metadata={"content_hash": content_hash})
    while not op.done:
        time.sleep(2)
        op = client.operations.get(op)
    if getattr(op, "error", None):
        raise RuntimeError(f"{path.name}: {op.error}")
    delete_docs(old_docs)  # xóa bản cũ SAU khi bản mới đã index xong
    return estimate_chunks(path.read_text(encoding="utf-8"))


def sync_one(store, path: Path, url: str, content_hash: str, old_docs: list, retries: int = 3) -> int:
    """Thử lại tối đa 3 lần cho lỗi tạm thời (mạng, rate limit)."""
    for attempt in range(1, retries + 1):
        try:
            return _sync_once(store, path, url, content_hash, old_docs)
        except Exception as e:
            if attempt == retries:
                raise
            log.warning("Retry %d/%d for %s: %s", attempt, retries - 1, path.name, e)
            time.sleep(5 * attempt)


def main() -> int:
    start = time.time()
    articles = scrape()
    store = get_or_create_store()
    index = store_index(store)

    counts = {"added": 0, "updated": 0, "skipped": 0, "removed": 0, "failed": 0, "chunks": 0}
    plan, seen = [], set()
    for a in articles:
        path, url = OUT_DIR / f"{slug_of(a)}.md", a["html_url"]
        seen.add(url)
        h = sha256(path.read_text(encoding="utf-8"))
        old = index.get(url, [])
        if not old:
            plan.append(("added", path, url, h, []))
        elif len(old) == 1 and doc_hash(old[0]) == h:
            counts["skipped"] += 1
        else:
            plan.append(("updated", path, url, h, old))

    log.info("Scraped %d articles; %d to upload", len(articles), len(plan))

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(sync_one, store, p, u, h, old): kind for kind, p, u, h, old in plan}
        for f in as_completed(futures):
            try:
                counts["chunks"] += f.result()
                counts[futures[f]] += 1
            except Exception as e:
                counts["failed"] += 1
                log.error("Upload failed: %s", e)

    # Bài đã bị xóa trên Zendesk -> xóa khỏi store.
    # Chốt an toàn: nếu scrape trả về quá ít (API lỗi), không xóa gì cả.
    gone = [u for u in index if u not in seen]
    if gone and len(articles) >= 0.5 * len(index):
        for u in gone:
            delete_docs(index[u])
            counts["removed"] += 1
    elif gone:
        log.warning("Skip removing %d docs: scrape returned too few articles", len(gone))

    counts["duration_s"] = round(time.time() - start, 1)
    log.info("RESULT added=%(added)d updated=%(updated)d skipped=%(skipped)d "
             "removed=%(removed)d failed=%(failed)d chunks~%(chunks)d", counts)
    Path("last_run.json").write_text(json.dumps(counts, indent=2))
    return 0 if counts["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())