import os
import subprocess
import threading
import pytest
from transcriber.providers.openai_transcriber import OpenAITranscriber


def make_audio(path, seconds):
  subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi",
                  "-i", f"sine=frequency=440:duration={seconds}", path], check=True)


@pytest.fixture
def transcriber(monkeypatch):
  t = OpenAITranscriber("test-key")
  calls = []

  def fake_api(chunk_path, language=None):
    assert os.path.getsize(chunk_path) < 25 * 1024 * 1024
    calls.append((chunk_path, language))
    return f" {os.path.basename(chunk_path)} "

  monkeypatch.setattr(t, "_OpenAITranscriber__transcribe_audio_file", fake_api)
  t.calls = calls
  return t


@pytest.mark.parametrize("ext", ["mp3", "wav", "m4a"])
def test_formats_and_chunking(tmp_path, transcriber, ext):
  src = tmp_path / f"meeting.{ext}"
  make_audio(str(src), 25 * 60)
  text = transcriber.transcribe(str(src), language="pt")
  assert text == "chunk_0000.mp3 chunk_0001.mp3 chunk_0002.mp3"
  assert {lang for _, lang in transcriber.calls} == {"pt"}
  assert not any(os.path.exists(p) for p, _ in transcriber.calls)  # temp chunks cleaned up


def test_concurrent_jobs_do_not_share_chunks(tmp_path, transcriber):
  files = []
  for i in range(2):
    files.append(str(tmp_path / f"m{i}.wav"))
    make_audio(files[-1], 15 * 60)
  results = {}
  threads = [threading.Thread(target=lambda f=f: results.__setitem__(f, transcriber.transcribe(f))) for f in files]
  [t.start() for t in threads]
  [t.join() for t in threads]
  assert all(r == "chunk_0000.mp3 chunk_0001.mp3" for r in results.values())
  assert len({os.path.dirname(p) for p, _ in transcriber.calls}) == 2


def test_rejects_non_audio(tmp_path, transcriber):
  bad = tmp_path / "notes.txt"
  bad.write_text("hello")
  with pytest.raises(ValueError):
    transcriber.transcribe(str(bad))
