import argparse
import csv
import re
import sys
import time
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin
from urllib.request import Request, urlopen


BASE_URL = "https://talents.esi.dz/scolar/pfe_list"
FIELD_NAMES = [
    "id",
    "annee_univ",
    "type",
    "reserve_pour",
    "intitule",
    "sigle",
    "coencadrants",
    "email_promoteur",
    "statut_validation",
    "detail_url",
    "source_page",
]


@dataclass
class Cell:
    text_parts: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    cfemails: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(unescape("".join(self.text_parts)).split())


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_table = 0
        self.current_row = None
        self.current_cell = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self.in_table += 1
        if not self.in_table:
            return
        if tag == "tr":
            self.current_row = []
        elif tag in {"td", "th"} and self.current_row is not None:
            self.current_cell = Cell()
        elif tag == "a" and self.current_cell is not None:
            href = attrs.get("href")
            cfemail = attrs.get("data-cfemail")
            if href:
                self.current_cell.links.append(href)
            if cfemail:
                self.current_cell.cfemails.append(cfemail)

    def handle_data(self, data):
        if self.current_cell is not None:
            self.current_cell.text_parts.append(data)

    def handle_entityref(self, name):
        if self.current_cell is not None:
            self.current_cell.text_parts.append(f"&{name};")

    def handle_charref(self, name):
        if self.current_cell is not None:
            self.current_cell.text_parts.append(f"&#{name};")

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.current_cell is not None:
            self.current_row.append(self.current_cell)
            self.current_cell = None
        elif tag == "tr" and self.current_row is not None:
            if self.current_row:
                self.rows.append(self.current_row)
            self.current_row = None
        elif tag == "table" and self.in_table:
            self.in_table -= 1


def fetch_html(url: str, timeout: int, retries: int = 3) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    }
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            request = Request(url, headers=headers)
            with urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(attempt)
    raise RuntimeError(f"Unable to fetch {url}: {last_error}")


def decode_cfemail(encoded: str) -> str:
    key = int(encoded[:2], 16)
    return "".join(chr(int(encoded[i : i + 2], 16) ^ key) for i in range(2, len(encoded), 2))


def max_page_number(html: str) -> int:
    pages = [int(value) for value in re.findall(r"[?&]page=(\d+)", html)]
    return max(pages, default=1)


def parse_rows(html: str, page_url: str) -> list[dict[str, str]]:
    parser = TableParser()
    parser.feed(html)
    parsed = []
    header_index = None
    for index, row in enumerate(parser.rows):
        texts = [cell.text for cell in row]
        if "ID" in texts and "Intitule" in texts and "Email promoteur" in texts:
            header_index = index
            break
    if header_index is None:
        return parsed

    for row in parser.rows[header_index + 1 :]:
        if len(row) < 10:
            continue
        detail_url = ""
        for link in row[9].links:
            if "/scolar/pfe_detail/" in link:
                detail_url = urljoin(page_url, link)
                break
        email = row[7].text
        if row[7].cfemails:
            email = decode_cfemail(row[7].cfemails[0])
        parsed.append(
            {
                "id": row[0].text,
                "annee_univ": row[1].text,
                "type": row[2].text,
                "reserve_pour": row[3].text,
                "intitule": row[4].text,
                "sigle": row[5].text,
                "coencadrants": row[6].text,
                "email_promoteur": email,
                "statut_validation": row[8].text,
                "detail_url": detail_url,
                "source_page": page_url,
            }
        )
    return parsed


def scrape(base_url: str, max_pages: int | None, delay: float, timeout: int) -> list[dict[str, str]]:
    first_url = f"{base_url}?page=1"
    first_html = fetch_html(first_url, timeout=timeout)
    discovered_pages = max_page_number(first_html)
    total_pages = min(max_pages, discovered_pages) if max_pages else discovered_pages
    all_rows = parse_rows(first_html, first_url)
    seen_ids = {row["id"] for row in all_rows}
    print(f"page 1/{total_pages}: {len(all_rows)} rows", file=sys.stderr)

    for page in range(2, total_pages + 1):
        time.sleep(delay)
        page_url = f"{base_url}?page={page}"
        html = fetch_html(page_url, timeout=timeout)
        rows = parse_rows(html, page_url)
        new_rows = [row for row in rows if row["id"] not in seen_ids]
        for row in new_rows:
            seen_ids.add(row["id"])
        all_rows.extend(new_rows)
        print(f"page {page}/{total_pages}: {len(new_rows)} rows", file=sys.stderr)
    return all_rows


def write_csv(rows: list[dict[str, str]], output_path: str) -> None:
    with open(output_path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=FIELD_NAMES)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    arg_parser = argparse.ArgumentParser(description="Scrape public PFE list from talents.esi.dz to CSV")
    arg_parser.add_argument("--output", default="pfes.csv")
    arg_parser.add_argument("--base-url", default=BASE_URL)
    arg_parser.add_argument("--max-pages", type=int)
    arg_parser.add_argument("--delay", type=float, default=0.25)
    arg_parser.add_argument("--timeout", type=int, default=30)
    args = arg_parser.parse_args()

    rows = scrape(args.base_url.rstrip("/"), args.max_pages, args.delay, args.timeout)
    write_csv(rows, args.output)
    print(f"Wrote {len(rows)} rows to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
