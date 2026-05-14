# Talents ESI PFE Scraper

Scrapes the public PFE list from `https://talents.esi.dz/scolar/pfe_list` and exports it to CSV.

## Usage

```bash
python3 scrape_pfes.py --output pfes.csv
```

Optional quick test:

```bash
python3 scrape_pfes.py --max-pages 1 --output pfes_sample.csv
```

The scraper uses only the Python standard library and decodes Cloudflare-protected email addresses found in the public table.
