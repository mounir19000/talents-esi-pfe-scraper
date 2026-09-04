# Talents ESI PFE Scraper

Scrapes the public PFE list from `https://talents.esi.dz/scolar/pfe_list` and exports it to CSV.

## Requirements

This scraper uses Playwright (a headless browser automation tool) to bypass Cloudflare JS challenges on the website. A bash script is provided to automate the setup of the python virtual environment and the installation of the required dependencies.

## Usage

Use the provided `run.sh` wrapper script. It requires your platform credentials to log in and fetch the records.

```bash
./run.sh <username> <password>
```

Example:
```bash
./run.sh user@esi.dz "my_password"
```

The script will:
1. Create a Python virtual environment (`venv`) if it doesn't exist.
2. Install `playwright` and the `chromium` browser binaries.
3. Run the python scraper (`scrape_pfes.py`) and bypass the Cloudflare challenge.
4. Output the results to `pfes.csv`.

## Manual Setup

If you prefer to run it manually without the bash script:

```bash
python3 -m venv venv
source venv/bin/activate
pip install playwright
playwright install chromium
python scrape_pfes.py --username your_email@esi.dz --password "your_password"
```
