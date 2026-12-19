# scraper.py
"""Lấy bài viết từ Zendesk Help Center của OptiSigns và lưu thành Markdown sạch."""
import re
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify as md

BASE_URL = "https://support.optisigns.com"
API_URL = f"{BASE_URL}/api/v2/help_center/en-us/articles.json"
OUT_DIR = Path("articles")


def fetch_all_articles() -> list[dict]:
    """Gọi Zendesk API, đi hết các trang."""
    articles, url = [], f"{API_URL}?per_page=100"
    while url:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        articles.extend(data["articles"])
        url = data.get("next_page")
    return [a for a in articles if not a.get("draft")]


def clean_html(html: str) -> str:
    """Bỏ phần rác, chuẩn hóa link, đổi video nhúng thành link, đổi bảng callout thành blockquote."""
    soup = BeautifulSoup(html or "", "html.parser")

    for tag in soup(["script", "style", "nav", "footer", "form"]):
        tag.decompose()

    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if src:
            link = soup.new_tag("a", href=urljoin(BASE_URL, src))
            link.string = "Embedded video"
            iframe.replace_with(link)
        else:
            iframe.decompose()

    # Bảng 1 cột (khung TIP/NOTE/WARNING của Zendesk) -> blockquote
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if rows and all(len(r.find_all(["td", "th"])) <= 1 for r in rows):
            bq = soup.new_tag("blockquote")
            for cell in table.find_all(["td", "th"]):
                if not cell.get_text(strip=True):
                    continue
                p = soup.new_tag("p")
                for child in list(cell.contents):
                    p.append(child)
                bq.append(p)
            table.replace_with(bq)

    # Link neo (#...) giữ nguyên; link tương đối khác -> tuyệt đối
    for a in soup.find_all("a", href=True):
        if not a["href"].startswith("#"):
            a["href"] = urljoin(BASE_URL, a["href"])
    for img in soup.find_all("img", src=True):
        img["src"] = urljoin(BASE_URL, img["src"])

    return str(soup)


def to_markdown(article: dict) -> str:
    body = md(
        clean_html(article["body"]),
        heading_style="ATX",       # dùng # thay vì gạch chân
        bullets="-",
        code_language="",
    )
    body = re.sub(r"\n{3,}", "\n\n", body).strip()  # gộp dòng trống thừa
    body = re.split(r"\n#+\s*That[’']s all!?", body)[0].strip()  # bỏ footer chung
    return (
        f"# {article['title']}\n\n"
        f"Article URL: {article['html_url']}\n\n"
        f"{body}\n"
    )


def slug_of(article: dict) -> str:
    # html_url kết thúc bằng /articles/123456-ten-bai -> lấy phần cuối, ổn định giữa các lần chạy
    return article["html_url"].rstrip("/").split("/")[-1]


def scrape() -> list[dict]:
    OUT_DIR.mkdir(exist_ok=True)
    articles = fetch_all_articles()
    for a in articles:
        (OUT_DIR / f"{slug_of(a)}.md").write_text(to_markdown(a), encoding="utf-8")
    print(f"Saved {len(articles)} articles to {OUT_DIR}/")
    return articles


if __name__ == "__main__":
    scrape()