import os
import glob
import logging
import subprocess
import tempfile
from openai import OpenAI
from transcriber import BaseTranscriber 
from transcriber.utils import validate_path
from transcriber.constants import MAX_CONCURRENT_TRANSCRIPTIONS, LOG_TAG_OPENAI
from concurrent.futures import ThreadPoolExecutor

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

class OpenAITranscriber(BaseTranscriber):
  MAX_CHUNK_LENGTH_IN_SECONDS = 10 * 60
  
  def __init__(self, api_key):
    if not api_key:
      raise ValueError(f"API key not defined for OpenAI. Please set it using OPENAI_API_KEY environment variable.")
    
    self.openai_client = OpenAI(api_key=api_key)
    
  def __transcribe_audio_file(self, audio_file_path, language=None):
    with open(audio_file_path, "rb") as audio_to_transcribe:
      params = {
        "model": "whisper-1",
        "file": audio_to_transcribe,
      }
      if language:
        params["language"] = language
      
      transcript_obj = self.openai_client.audio.transcriptions.create(**params)

    return transcript_obj.text

  def __transcribe_single_chunk(self, audio_chunk, language=None):
    logging.info(f"{LOG_TAG_OPENAI} Starting transcription of single chunk...")
    transcript = self.__transcribe_audio_file(audio_chunk, language)
    logging.info(f"{LOG_TAG_OPENAI} Finished transcribing single chunk.")
    return transcript

  def __split_audio(self, audio_file_path, chunks_dir):
    # ffmpeg streams the file, so memory stays flat for long recordings and any format (mp3, wav, m4a...) works.
    # Mono 16 kHz 64 kbps keeps a 10-minute chunk around 5 MB, well under Whisper's 25 MB limit.
    logging.info(f"{LOG_TAG_OPENAI} Splitting audio into {self.MAX_CHUNK_LENGTH_IN_SECONDS}s chunks...")
    try:
      subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", audio_file_path,
         "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k",
         "-f", "segment", "-segment_time", str(self.MAX_CHUNK_LENGTH_IN_SECONDS),
         os.path.join(chunks_dir, "chunk_%04d.mp3")],
        check=True, capture_output=True, text=True,
      )
    except subprocess.CalledProcessError as e:
      raise RuntimeError(f"ffmpeg could not read the audio file: {e.stderr.strip()}")
    chunk_file_paths = sorted(glob.glob(os.path.join(chunks_dir, "chunk_*.mp3")))
    logging.info(f"{LOG_TAG_OPENAI} Audio split into {len(chunk_file_paths)} chunks.")
    return chunk_file_paths

  def __threading_transcription(self, chunk_file_paths, language=None) -> str:
    if not chunk_file_paths:
      raise ValueError("No chunk file paths provided for transcription.")

    results = [""] * len(chunk_file_paths)
    max_workers = min(MAX_CONCURRENT_TRANSCRIPTIONS, len(chunk_file_paths))
    logging.info(f"{LOG_TAG_OPENAI} Processing {len(chunk_file_paths)} chunks with {max_workers} concurrent workers...")
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
      results = list(pool.map(lambda chunk: self.__transcribe_single_chunk(chunk, language), chunk_file_paths))

    return " ".join(r.strip() for r in results if r.strip())
    
  def transcribe(self, audio_file_path, language=None) -> str:
    validate_path(audio_file_path)

    try:
      if language:
        logging.info(f"{LOG_TAG_OPENAI} Using specified language: {language}")
      else:
        logging.info(f"{LOG_TAG_OPENAI} Auto-detecting language...")

      # A private temp dir per call, so concurrent transcriptions never share or delete each other's chunks.
      with tempfile.TemporaryDirectory(prefix="transcriber_chunks_") as chunks_dir:
        chunk_file_paths = self.__split_audio(audio_file_path, chunks_dir)
        return self.__threading_transcription(chunk_file_paths=chunk_file_paths, language=language)
    except Exception as e:
      logging.error(f"{LOG_TAG_OPENAI} An error occurred during transcription: {e}")
      raise RuntimeError(f"An error occurred during transcription: {e}")
