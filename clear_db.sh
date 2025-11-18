#!/bin/bash
# Quick script to clear database without confirmation

cd "$(dirname "$0")"
. venv/bin/activate
python clear_db.py --force

