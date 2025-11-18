#!/usr/bin/env python3
"""
Clear all data from the database and reset it.
"""

from database import engine, Base, SessionLocal
from sqlalchemy import text
import shutil
from pathlib import Path

def clear_database():
    """Drop all tables and recreate them"""
    print("🗑️  Dropping all tables...")
    Base.metadata.drop_all(bind=engine)
    
    print("🔨 Creating fresh tables...")
    Base.metadata.create_all(bind=engine)
    
    print("✅ Database cleared and reset!")

def clear_uploads():
    """Remove all uploaded files"""
    uploads_dir = Path("uploads")
    if uploads_dir.exists():
        print("🗑️  Clearing uploads directory...")
        shutil.rmtree(uploads_dir)
        uploads_dir.mkdir(exist_ok=True)
        print("✅ Uploads directory cleared!")
    else:
        print("ℹ️  No uploads directory to clear")

def main():
    import sys
    
    print("\n" + "="*50)
    print("  PODCAST WHISPERER - DATABASE RESET")
    print("="*50 + "\n")
    
    # Check if --force flag is provided
    if "--force" not in sys.argv:
        print("⚠️  This will DELETE ALL episodes, transcripts, uploads, statstics and reset the database.")
        print("Usage: python clear_db.py --force")
        print("Or use: ./clear_db.sh")
        return
    
    try:
        clear_database()
        clear_uploads()
        print("\n✨ All done! Database is fresh and ready.\n")
    except Exception as e:
        print(f"\n❌ Error: {e}\n")
        raise

if __name__ == "__main__":
    main()

