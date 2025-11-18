from faster_whisper import WhisperModel
import os
import platform
from typing import Optional, Callable
from config import settings
from database import SessionLocal
import logging
import time
from datetime import timedelta
from sqlalchemy import text

logger = logging.getLogger(__name__)


class TranscriptionStats:
    """Track transcription statistics for better predictions"""
    
    @staticmethod
    def save_stats(audio_duration: float, transcription_time: float, 
                   segment_count: int, char_count: int):
        """Save transcription statistics to database"""
        try:
            db = SessionLocal()
            
            # Get device info
            device = settings.whisper_device
            gpu_name = None
            
            if device == "cuda":
                try:
                    import torch
                    if torch.cuda.is_available():
                        gpu_name = torch.cuda.get_device_name(0)
                except:
                    pass
            
            # Get system info
            system_info = {
                'model': settings.whisper_model,
                'threads': settings.num_threads,
                'device': device,
                'compute_type': settings.whisper_compute_type,
                'platform': platform.system(),
                'processor': platform.processor() or platform.machine(),
                'gpu_name': gpu_name
            }
            
            # Calculate metrics
            realtime_factor = transcription_time / audio_duration if audio_duration > 0 else 0
            chars_per_second = char_count / transcription_time if transcription_time > 0 else 0
            
            db.execute(text("""
                INSERT INTO transcription_stats 
                (audio_duration, transcription_time, segment_count, char_count, 
                 realtime_factor, chars_per_second, model_name, num_threads, 
                 device_type, compute_type, gpu_name, platform, processor, created_at)
                VALUES 
                (:audio_duration, :transcription_time, :segment_count, :char_count,
                 :realtime_factor, :chars_per_second, :model_name, :num_threads,
                 :device_type, :compute_type, :gpu_name, :platform, :processor, NOW())
            """), {
                'audio_duration': audio_duration,
                'transcription_time': transcription_time,
                'segment_count': segment_count,
                'char_count': char_count,
                'realtime_factor': realtime_factor,
                'chars_per_second': chars_per_second,
                'model_name': system_info['model'],
                'num_threads': system_info['threads'],
                'device_type': system_info['device'],
                'compute_type': system_info['compute_type'],
                'gpu_name': system_info['gpu_name'],
                'platform': system_info['platform'],
                'processor': system_info['processor']
            })
            db.commit()
            db.close()
        except Exception as e:
            logger.warning(f"Could not save transcription stats: {e}")
    
    @staticmethod
    def get_estimated_time(audio_duration: float) -> Optional[float]:
        """Estimate transcription time based on historical data"""
        try:
            db = SessionLocal()
            
            # Get average realtime factor for similar configurations
            # Match on model, device, and compute_type for accurate predictions
            result = db.execute(text("""
                SELECT AVG(realtime_factor) as avg_rtf, COUNT(*) as count
                FROM transcription_stats
                WHERE model_name = :model_name
                  AND device_type = :device_type
                  AND compute_type = :compute_type
                  AND created_at > NOW() - INTERVAL '30 days'
                HAVING COUNT(*) >= 2
            """), {
                'model_name': settings.whisper_model,
                'device_type': settings.whisper_device,
                'compute_type': settings.whisper_compute_type
            }).fetchone()
            
            db.close()
            
            if result and result.avg_rtf and result.count >= 2:
                return audio_duration * float(result.avg_rtf)
        except Exception:
            pass
        
        return None


class TranscriptionService:
    def __init__(self):
        self.model = None
        self.model_name = settings.whisper_model
    
    def _load_model(self):
        """Lazy load the Whisper model"""
        if self.model is None:
            device = settings.whisper_device
            compute_type = settings.whisper_compute_type
            
            # Set environment variables for CPU optimization (if using CPU)
            if device == "cpu":
                os.environ['OMP_NUM_THREADS'] = str(settings.num_threads)
                os.environ['MKL_NUM_THREADS'] = str(settings.num_threads)
            
            device_info = f"{device.upper()}"
            if device == "cpu":
                device_info += f" ({settings.num_threads} threads)"
            elif device == "cuda":
                try:
                    import torch
                    if torch.cuda.is_available():
                        gpu_name = torch.cuda.get_device_name(0)
                        device_info += f" ({gpu_name})"
                except:
                    pass
            
            logger.info(f"ℹ️  Using faster-whisper on {device_info}, compute_type={compute_type}")
            
            # Load faster-whisper model
            self.model = WhisperModel(
                self.model_name,
                device=device,
                compute_type=compute_type,
                cpu_threads=settings.num_threads if device == "cpu" else 4,
                num_workers=1
            )
        return self.model
    
    def transcribe(self, audio_path: str, progress_callback: Optional[Callable] = None) -> str:
        """
        Transcribe audio file using faster-whisper
        
        Args:
            audio_path: Path to the audio file
            progress_callback: Optional callback function(segment_idx, total_segments, text)
            
        Returns:
            Transcribed text
        """
        start_time = time.time()
        logger.info(f"🎤 Loading faster-whisper model: {self.model_name}")
        
        model = self._load_model()
        
        load_time = time.time() - start_time
        logger.info(f"✅ Model loaded in {load_time:.1f}s")
        
        # Get audio duration for progress estimates
        audio_duration = None
        try:
            import subprocess
            duration_cmd = ['ffprobe', '-v', 'error', '-show_entries', 
                          'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', 
                          audio_path]
            audio_duration = float(subprocess.check_output(duration_cmd).decode().strip())
            duration_str = str(timedelta(seconds=int(audio_duration)))
            
            # Get estimated time from historical data
            estimated_time = TranscriptionStats.get_estimated_time(audio_duration)
            if estimated_time:
                eta_str = str(timedelta(seconds=int(estimated_time)))
                logger.info(f"🎵 Audio: {duration_str} | Estimated time: {eta_str} (based on history)")
            else:
                logger.info(f"🎵 Audio: {duration_str} | No historical data for ETA")
        except Exception as e:
            logger.warning(f"Could not determine audio duration: {e}")
        
        logger.info(f"🚀 Starting transcription (model: {self.model_name}, threads: {settings.num_threads})")
        
        transcription_start = time.time()
        last_progress_log = [0.0]  # Track last progress log time
        progress_bar_width = 40
        
        # faster-whisper returns segments as an iterator
        segments, info = model.transcribe(
            audio_path,
            language=None,  # Auto-detect language
            beam_size=5,  # Good balance of quality/speed
            vad_filter=True,  # Voice Activity Detection (removes silence)
            vad_parameters=dict(min_silence_duration_ms=500),
            temperature=0.0,  # Deterministic output
            compression_ratio_threshold=2.4,
            log_prob_threshold=-1.0,
            no_speech_threshold=0.6,
            condition_on_previous_text=True,
        )
        
        logger.info(f"🎯 Language: {info.language} ({info.language_probability:.0%})")
        
        # Process segments with improved progress tracking
        transcript_parts = []
        segment_count = 0
        audio_processed = 0.0  # Track audio seconds processed
        
        for segment in segments:
            segment_count += 1
            transcript_parts.append(segment.text)
            audio_processed = segment.end  # Track how much audio we've processed
            
            elapsed = time.time() - transcription_start
            
            # Log progress every 10 seconds (not every N segments)
            if elapsed - last_progress_log[0] >= 10:
                last_progress_log[0] = elapsed
                
                if audio_duration and audio_duration > 0:
                    # Calculate progress based on actual audio processed
                    percent = min((audio_processed / audio_duration) * 100, 99)
                    
                    # Calculate ETA based on current processing rate
                    rate = elapsed / audio_processed if audio_processed > 0 else 0
                    remaining_audio = audio_duration - audio_processed
                    eta_seconds = rate * remaining_audio
                    
                    # Create progress bar
                    filled = int(progress_bar_width * percent / 100)
                    bar = '█' * filled + '░' * (progress_bar_width - filled)
                    
                    eta_str = str(timedelta(seconds=int(eta_seconds)))
                    elapsed_str = str(timedelta(seconds=int(elapsed)))
                    
                    # Use print with \r to update same line
                    print(f"\r[{bar}] {percent:.0f}% | {elapsed_str} elapsed | ETA: {eta_str}", end='', flush=True)
                else:
                    # No duration info - just show elapsed time and segment count
                    elapsed_str = str(timedelta(seconds=int(elapsed)))
                    print(f"\r⏱️  {elapsed_str} elapsed | {segment_count} segments processed", end='', flush=True)
        
        # Combine all segments
        transcript = " ".join(transcript_parts)
        
        # Print newline after progress bar
        print()  # Move to next line after progress updates
        
        total_time = time.time() - start_time
        transcription_time = time.time() - transcription_start
        
        # Calculate realtime factor
        rtf = transcription_time / audio_duration if audio_duration else 0
        
        logger.info("=" * 80)
        logger.info(f"✅ Transcription complete!")
        logger.info(f"📝 Segments: {segment_count} | Characters: {len(transcript):,}")
        logger.info(f"⏱️  Time: {str(timedelta(seconds=int(transcription_time)))} | Realtime factor: {rtf:.2f}x")
        if audio_duration:
            logger.info(f"🚀 Speed: {audio_duration/60:.1f}min audio in {transcription_time/60:.1f}min")
        logger.info("=" * 80)
        
        # Save statistics for future predictions
        if audio_duration:
            TranscriptionStats.save_stats(
                audio_duration=audio_duration,
                transcription_time=transcription_time,
                segment_count=segment_count,
                char_count=len(transcript)
            )
        
        return transcript


transcription_service = TranscriptionService()

