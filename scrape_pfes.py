import argparse
import csv
import re
import sys
import time
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin
from playwright.sync_api import sync_playwright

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
    arg_parser.add_argument("--delay", type=float, default=1.0)
    arg_parser.add_argument("--timeout", type=int, default=30000)
    arg_parser.add_argument("--username", help="Username for authentication")
    arg_parser.add_argument("--password", help="Password for authentication")
    args = arg_parser.parse_args()

    base_url_cleaned = args.base_url.rstrip("/")
    domain_base = base_url_cleaned.split("/scolar")[0]
    
    if not (args.username and args.password):
        print("Error: Both --username and --password are required for authentication.", file=sys.stderr)
        return 1

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)")
        page = context.new_page()

        login_url = urljoin(domain_base, "/accounts/login/")
        print(f"Logging in to {login_url}...", file=sys.stderr)
        page.goto(login_url)
        page.fill('input[name="username"]', args.username)
        page.fill('input[name="password"]', args.password)
        page.click('input[type="submit"], button[type="submit"]')
        
        # Wait for either dashboard or failure
        page.wait_for_load_state('networkidle')
        if 'accounts/login' in page.url or page.locator('.errorlist').count() > 0:
            print("Login failed!", file=sys.stderr)
            browser.close()
            return 1
        
        print("Login successful!", file=sys.stderr)
        
        all_rows = []
        seen_ids = set()
        
        first_url = f"{base_url_cleaned}?page=1"
        page.goto(first_url)
        page.wait_for_load_state('networkidle')
        first_html = page.content()
        
        discovered_pages = max_page_number(first_html)
        total_pages = min(args.max_pages, discovered_pages) if args.max_pages else discovered_pages
        
        rows = parse_rows(first_html, first_url)
        for row in rows:
            if row["id"] not in seen_ids:
                seen_ids.add(row["id"])
                all_rows.append(row)
                
        print(f"page 1/{total_pages}: {len(rows)} rows", file=sys.stderr)

        for p_num in range(2, total_pages + 1):
            time.sleep(args.delay)
            page_url = f"{base_url_cleaned}?page={p_num}"
            page.goto(page_url)
            page.wait_for_load_state('networkidle')
            html = page.content()
            
            rows = parse_rows(html, page_url)
            new_rows = [row for row in rows if row["id"] not in seen_ids]
            for row in new_rows:
                seen_ids.add(row["id"])
            all_rows.extend(new_rows)
            print(f"page {p_num}/{total_pages}: {len(new_rows)} rows", file=sys.stderr)
            
        browser.close()

    write_csv(all_rows, args.output)
    print(f"Wrote {len(all_rows)} rows to {args.output}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
