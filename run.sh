#!/bin/bash

# Check if arguments are provided
if [ "$#" -ne 2 ]; then
    echo "Usage: ./run.sh <username> <password>"
    echo "Example: ./run.sh mm_mostefai@esi.dz \"my_password\""
    exit 1
fi

USERNAME=$1
PASSWORD=$2

echo "Setting up Python Virtual Environment..."

# Create venv if it doesn't exist
if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "Virtual environment created."
fi

# Activate venv
source venv/bin/activate

# Install requirements
echo "Installing dependencies (playwright)..."
pip install -q playwright
playwright install chromium

echo "Dependencies installed. Running scraper..."

# Run the python script with the provided credentials
python scrape_pfes.py --username "$USERNAME" --password "$PASSWORD"

echo "Done!"
