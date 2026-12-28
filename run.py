#!/usr/bin/env python3
"""Run Job Application Tracker.

Usage:
    python3 run.py            # http://127.0.0.1:8000
    PORT=9000 python3 run.py

Author: Aryanmouli Cherupalli
"""
from app.server import main

if __name__ == "__main__":
    main()
