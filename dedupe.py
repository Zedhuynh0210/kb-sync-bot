# dedupe.py - xóa document trùng display_name, giữ lại 1 bản
from collections import defaultdict
from uploader import client, get_or_create_store

store = get_or_create_store()
groups = defaultdict(list)
for d in client.file_search_stores.documents.list(parent=store.name):
    groups[d.display_name].append(d)

removed = 0
for name, docs in groups.items():
    for d in docs[1:]:
        client.file_search_stores.documents.delete(name=d.name, config={"force": True})
        removed += 1
print(f"Removed {removed} duplicates, {len(groups)} unique documents left")