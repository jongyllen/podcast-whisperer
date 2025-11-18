#!/usr/bin/env python3
"""
CLI tool for processing podcast audio files.
Handles transcription and embedding generation.
"""
import argparse
import logging
import sys
import os
import warnings
from pathlib import Path
from datetime import datetime
from typing import Optional

# Suppress urllib3 OpenSSL warning before any imports that use it
warnings.filterwarnings('ignore', message='.*urllib3.*', category=Warning)
warnings.filterwarnings('ignore', message='.*OpenSSL.*', category=Warning)

from database import SessionLocal, Episode, Chunk, init_db
from sqlalchemy import text
from services.transcription import transcription_service
from services.chunking import chunk_text
from services.embedding import embedding_service
from config import settings

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Suppress noisy logs
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("huggingface_hub").setLevel(logging.WARNING)


def extract_metadata(filename: str) -> dict:
    """Extract metadata from filename."""
    # Remove extension
    name = Path(filename).stem
    
    # Try to parse structured filenames like: podcastname_episodetitle_YYYYMMDD_*.mp3
    parts = name.split('_')
    
    metadata = {
        'podcast_name': None,
        'title': None,
        'episode_number': None
    }
    
    if len(parts) >= 2:
        metadata['podcast_name'] = parts[0].replace('_', ' ').title()
        metadata['title'] = parts[1].replace('_', ' ').title()
    
    return metadata


def process_audio_file(
    audio_path: str,
    podcast_name: Optional[str] = None,
    title: Optional[str] = None,
    episode_number: Optional[int] = None,
    tags: Optional[str] = None,
    skip_existing: bool = False
) -> None:
    """Process an audio file: transcribe and generate embeddings."""
    
    audio_path_obj = Path(audio_path)
    if not audio_path_obj.exists():
        logger.error(f"Audio file not found: {audio_path}")
        sys.exit(1)
    
    filename = audio_path_obj.name
    logger.info(f"Processing audio file: {filename}")
    
    # Initialize database
    init_db()
    db = SessionLocal()
    
    try:
        # Check if already processed
        existing = db.query(Episode).filter(Episode.filename == filename).first()
        if existing:
            if skip_existing and existing.status == 'completed':
                logger.info(f"Episode already processed (ID: {existing.id}). Skipping.")
                return
            elif existing.status == 'completed':
                logger.warning(f"Episode already processed (ID: {existing.id}). Re-processing...")
                # Delete existing chunks
                db.query(Chunk).filter(Chunk.episode_id == existing.id).delete()
                db.commit()
                episode = existing
                episode.status = 'processing'
                episode.transcript = None
            else:
                logger.info(f"Found incomplete episode (ID: {existing.id}). Continuing...")
                episode = existing
        else:
            # Extract metadata from filename if not provided
            auto_metadata = extract_metadata(filename)
            
            # Determine final metadata (explicit args override auto-detected)
            final_podcast = podcast_name or auto_metadata['podcast_name']
            final_title = title or auto_metadata['title'] or filename
            final_episode_num = episode_number or auto_metadata['episode_number']
            
            # Log what will be used
            logger.info("📋 Metadata:")
            if final_podcast:
                logger.info(f"  Podcast: {final_podcast}")
            if final_title and final_title != filename:
                logger.info(f"  Title: {final_title}")
            if final_episode_num:
                logger.info(f"  Episode: {final_episode_num}")
            
            # Create new episode
            episode = Episode(
                filename=filename,
                podcast_name=final_podcast,
                title=final_title,
                episode_number=final_episode_num,
                tags=tags,
                status='processing'
            )
            db.add(episode)
            db.commit()
            db.refresh(episode)
            logger.info(f"Created episode record (ID: {episode.id})")
        
        # Step 1: Transcription
        if not episode.transcript:
            logger.info("=" * 80)
            logger.info("STEP 1: TRANSCRIPTION")
            logger.info("=" * 80)
            
            transcript = transcription_service.transcribe(str(audio_path_obj))
            
            episode.transcript = transcript
            episode.status = 'transcribed'
            db.commit()
            
            logger.info(f"✓ Transcription complete ({len(transcript)} chars)")
        else:
            logger.info(f"Using existing transcript ({len(episode.transcript)} chars)")
        
        # Step 2: Chunking
        logger.info("=" * 80)
        logger.info("STEP 2: CHUNKING")
        logger.info("=" * 80)
        
        chunks = chunk_text(
            episode.transcript,
            chunk_size=settings.chunk_size,
            overlap=settings.chunk_overlap
        )
        logger.info(f"Created {len(chunks)} chunks")
        
        # Step 3: Embedding
        logger.info("=" * 80)
        logger.info("STEP 3: EMBEDDING GENERATION")
        logger.info("=" * 80)
        
        texts = [chunk['text'] for chunk in chunks]
        embeddings = embedding_service.generate_embeddings_batch(texts)
        
        # Step 4: Store in database
        logger.info("=" * 80)
        logger.info("STEP 4: STORING IN DATABASE")
        logger.info("=" * 80)
        
        for chunk_data, embedding in zip(chunks, embeddings):
            chunk_obj = Chunk(
                episode_id=episode.id,
                text=chunk_data['text'],
                start_time=chunk_data['start'],
                end_time=chunk_data['end'],
                embedding=embedding
            )
            db.add(chunk_obj)
        
        episode.status = 'completed'
        db.commit()
        
        logger.info("=" * 80)
        logger.info(f"✓ PROCESSING COMPLETE")
        logger.info(f"  Episode ID: {episode.id}")
        logger.info(f"  Title: {episode.title}")
        logger.info(f"  Podcast: {episode.podcast_name or 'N/A'}")
        logger.info(f"  Chunks: {len(chunks)}")
        logger.info("=" * 80)
        
    except Exception as e:
        logger.error(f"Error processing audio: {e}", exc_info=True)
        if episode:
            episode.status = 'failed'
            db.commit()
        sys.exit(1)
    finally:
        db.close()


def list_episodes():
    """List all episodes in the database."""
    init_db()
    db = SessionLocal()
    
    try:
        episodes = db.query(Episode).order_by(Episode.created_at.desc()).all()
        
        if not episodes:
            print("No episodes found in database.")
            return
        
        print(f"\n{'ID':<5} {'Status':<12} {'Podcast':<30} {'Title':<50}")
        print("=" * 100)
        
        for ep in episodes:
            podcast = (ep.podcast_name or 'N/A')[:29]
            title = (ep.title or ep.filename)[:49]
            print(f"{ep.id:<5} {ep.status:<12} {podcast:<30} {title:<50}")
        
        print(f"\nTotal: {len(episodes)} episodes")
        
    finally:
        db.close()


def update_episode(episode_id: int, podcast_name: Optional[str] = None, 
                   title: Optional[str] = None, episode_number: Optional[int] = None, 
                   tags: Optional[str] = None):
    """Update episode metadata."""
    init_db()
    db = SessionLocal()
    
    try:
        # Find the episode
        episode = db.query(Episode).filter(Episode.id == episode_id).first()
        
        if not episode:
            logger.error(f"Episode with ID {episode_id} not found.")
            sys.exit(1)
        
        # Show current metadata
        print(f"\n{'='*80}")
        print(f"Episode ID: {episode.id}")
        print(f"Current metadata:")
        print(f"  Podcast: {episode.podcast_name or 'N/A'}")
        print(f"  Title: {episode.title or episode.filename}")
        print(f"  Episode #: {episode.episode_number or 'N/A'}")
        print(f"  Tags: {episode.tags or 'N/A'}")
        print(f"{'='*80}\n")
        
        # Track what changed
        changes = []
        
        # Update fields if provided
        if podcast_name is not None:
            old_value = episode.podcast_name or 'N/A'
            episode.podcast_name = podcast_name
            changes.append(f"Podcast: '{old_value}' → '{podcast_name}'")
        
        if title is not None:
            old_value = episode.title or episode.filename
            episode.title = title
            changes.append(f"Title: '{old_value}' → '{title}'")
        
        if episode_number is not None:
            old_value = episode.episode_number or 'N/A'
            episode.episode_number = episode_number
            changes.append(f"Episode #: '{old_value}' → '{episode_number}'")
        
        if tags is not None:
            old_value = episode.tags or 'N/A'
            episode.tags = tags
            changes.append(f"Tags: '{old_value}' → '{tags}'")
        
        if not changes:
            print("❌ No changes specified. Use --podcast, --title, --episode, or --tags")
            return
        
        # Show changes and confirm
        print("Changes to be made:")
        for change in changes:
            print(f"  • {change}")
        print()
        
        # Commit changes
        db.commit()
        
        logger.info(f"✅ Successfully updated episode {episode_id}")
        print(f"✅ Episode {episode_id} updated successfully.\n")
        
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating episode: {e}")
        raise
    finally:
        db.close()


def delete_episode(episode_id: int, force: bool = False):
    """Delete an episode and all associated data (chunks, embeddings, stats)."""
    init_db()
    db = SessionLocal()
    
    try:
        # Find the episode
        episode = db.query(Episode).filter(Episode.id == episode_id).first()
        
        if not episode:
            logger.error(f"Episode with ID {episode_id} not found.")
            sys.exit(1)
        
        # Show episode info
        print(f"\n{'='*80}")
        print(f"Episode ID: {episode.id}")
        print(f"Podcast: {episode.podcast_name or 'N/A'}")
        print(f"Title: {episode.title or episode.filename}")
        print(f"Status: {episode.status}")
        print(f"Created: {episode.created_at}")
        
        # Count associated data
        chunk_count = db.query(Chunk).filter(Chunk.episode_id == episode_id).count()
        print(f"\nAssociated data:")
        print(f"  - {chunk_count} chunks (with embeddings)")
        
        # Check for job logs
        try:
            logs_result = db.execute(text("""
                SELECT COUNT(*) FROM job_logs WHERE episode_id = :episode_id
            """), {'episode_id': episode_id})
            logs_count = logs_result.scalar()
            if logs_count > 0:
                print(f"  - {logs_count} job log(s)")
        except Exception:
            # Table doesn't exist or error, rollback and skip
            db.rollback()
            pass
        
        # Get transcription stats count (if any) - table may not exist yet
        try:
            stats_result = db.execute(text("""
                SELECT COUNT(*) FROM transcription_stats 
                WHERE created_at >= :created_at 
                AND created_at <= :created_at + INTERVAL '1 hour'
            """), {'created_at': episode.created_at})
            stats_count = stats_result.scalar()
            if stats_count > 0:
                print(f"  - {stats_count} transcription stat record(s)")
        except Exception:
            # Table doesn't exist yet, rollback and skip stats check
            db.rollback()
            pass
        
        print(f"{'='*80}\n")
        
        # Confirm deletion
        if not force:
            print("⚠️  This will permanently delete the episode and all associated data.")
            response = input("Type 'delete' to confirm: ")
            if response.lower() != 'delete':
                print("Deletion cancelled.")
                return
        
        logger.info(f"Deleting episode {episode_id}...")
        
        # Delete job logs first (foreign key constraint)
        try:
            logs_deleted = db.execute(text("""
                DELETE FROM job_logs WHERE episode_id = :episode_id
            """), {'episode_id': episode_id})
            db.commit()  # Commit job logs deletion immediately
            logger.info(f"Deleted job logs")
        except Exception:
            # Table doesn't exist, rollback and skip
            db.rollback()
            logger.debug("job_logs table doesn't exist or error, skipping")
        
        # Delete chunks (cascades to embeddings via database)
        deleted_chunks = db.query(Chunk).filter(Chunk.episode_id == episode_id).delete()
        logger.info(f"Deleted {deleted_chunks} chunks")
        
        # Delete transcription stats (approximate by timestamp) - table may not exist yet
        try:
            db.execute(text("""
                DELETE FROM transcription_stats 
                WHERE created_at >= :created_at 
                AND created_at <= :created_at + INTERVAL '1 hour'
            """), {'created_at': episode.created_at})
            logger.info(f"Deleted transcription statistics")
        except Exception:
            # Table doesn't exist yet, rollback and skip stats deletion
            db.rollback()
            logger.debug("transcription_stats table doesn't exist, skipping stats deletion")
        
        # Delete the episode
        db.delete(episode)
        db.commit()
        
        logger.info(f"✅ Successfully deleted episode {episode_id}")
        print(f"\n✅ Episode {episode_id} and all associated data deleted successfully.\n")
        
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting episode: {e}")
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Process podcast audio files for transcription and embedding",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process a single file
  python cli.py process audio.mp3
  
  # Process with metadata
  python cli.py process audio.mp3 --podcast "My Podcast" --title "Episode 1"
  
  # Process multiple files
  python cli.py process *.mp3
  
  # List all episodes
  python cli.py list
  
  # Update episode metadata
  python cli.py update 123 --podcast "New Podcast Name" --title "New Title"
  python cli.py update 123 --episode 42 --tags "tech,ai"
  
  # Delete an episode by ID
  python cli.py delete 123
  python cli.py delete 123 --force  # Skip confirmation
  
  # Process directory (requires batch mode)
  python cli.py batch /path/to/podcasts/
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Command to run')
    
    # Process command
    process_parser = subparsers.add_parser('process', help='Process audio file(s)')
    process_parser.add_argument('files', nargs='+', help='Audio file(s) to process')
    process_parser.add_argument('--podcast', '-p', help='Podcast name')
    process_parser.add_argument('--title', '-t', help='Episode title')
    process_parser.add_argument('--episode', '-e', type=int, help='Episode number')
    process_parser.add_argument('--tags', help='Tags (comma-separated)')
    process_parser.add_argument('--skip-existing', action='store_true', 
                               help='Skip files that are already processed')
    
    # List command
    list_parser = subparsers.add_parser('list', help='List all episodes in database')
    
    # Update command
    update_parser = subparsers.add_parser('update', help='Update episode metadata')
    update_parser.add_argument('episode_id', type=int, help='Episode ID to update')
    update_parser.add_argument('--podcast', '-p', help='New podcast name')
    update_parser.add_argument('--title', '-t', help='New episode title')
    update_parser.add_argument('--episode', '-e', type=int, help='New episode number')
    update_parser.add_argument('--tags', help='New tags (comma-separated)')
    
    # Delete command
    delete_parser = subparsers.add_parser('delete', help='Delete an episode and all associated data')
    delete_parser.add_argument('episode_id', type=int, help='Episode ID to delete')
    delete_parser.add_argument('--force', action='store_true',
                              help='Skip confirmation prompt')
    
    # Batch command
    batch_parser = subparsers.add_parser('batch', help='Process all audio files in a directory')
    batch_parser.add_argument('directory', help='Directory containing audio files')
    batch_parser.add_argument('--podcast', '-p', help='Podcast name (for all files)')
    batch_parser.add_argument('--skip-existing', action='store_true',
                             help='Skip files that are already processed')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Set CPU thread optimization
    os.environ['OMP_NUM_THREADS'] = str(settings.num_threads)
    os.environ['MKL_NUM_THREADS'] = str(settings.num_threads)
    os.environ['VECLIB_MAXIMUM_THREADS'] = str(settings.num_threads)
    os.environ['NUMEXPR_NUM_THREADS'] = str(settings.num_threads)
    
    if args.command == 'list':
        list_episodes()
    
    elif args.command == 'update':
        update_episode(
            args.episode_id,
            podcast_name=args.podcast,
            title=args.title,
            episode_number=args.episode,
            tags=args.tags
        )
    
    elif args.command == 'delete':
        delete_episode(args.episode_id, force=args.force)
    
    elif args.command == 'process':
        for audio_file in args.files:
            process_audio_file(
                audio_file,
                podcast_name=args.podcast,
                title=args.title,
                episode_number=args.episode,
                tags=args.tags,
                skip_existing=args.skip_existing
            )
    
    elif args.command == 'batch':
        directory = Path(args.directory)
        if not directory.is_dir():
            logger.error(f"Not a directory: {directory}")
            sys.exit(1)
        
        # Find all audio files
        audio_extensions = {'.mp3', '.wav', '.m4a', '.flac', '.ogg', '.opus'}
        audio_files = [
            f for f in directory.iterdir()
            if f.is_file() and f.suffix.lower() in audio_extensions
        ]
        
        if not audio_files:
            logger.error(f"No audio files found in {directory}")
            sys.exit(1)
        
        logger.info(f"Found {len(audio_files)} audio files")
        
        for i, audio_file in enumerate(audio_files, 1):
            logger.info(f"\n{'='*80}")
            logger.info(f"Processing file {i}/{len(audio_files)}: {audio_file.name}")
            logger.info(f"{'='*80}")
            
            process_audio_file(
                str(audio_file),
                podcast_name=args.podcast,
                skip_existing=args.skip_existing
            )


if __name__ == '__main__':
    main()

