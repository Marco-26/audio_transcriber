import logging
import magic
from pathlib import Path
from transcriber.constants import LOG_TAG_UTILS
  
def save_transcript(transcript):
  with open("transcript.txt", "w", encoding="utf-8") as output_file:
      output_file.write(transcript)

  logging.info(f"{LOG_TAG_UTILS} Transcript saved to transcript.txt")
  
def validate_path(audio_file_path):  
  if not Path(audio_file_path).exists() or not Path(audio_file_path).is_file():
    raise FileNotFoundError(f"The file '{audio_file_path}' does not exist or is not a file.")

  mime = magic.from_file(audio_file_path, mime=True)
  # libmagic reports mp4/m4a containers as video/mp4 even when they only hold audio
  if not (mime.startswith('audio/') or mime == 'video/mp4'):
    raise ValueError(f"Only audio files are allowed")