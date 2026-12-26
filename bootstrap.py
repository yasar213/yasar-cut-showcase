"""Install/update dependencies only when the requirements file changes."""
import hashlib
from pathlib import Path
import subprocess
import sys

root=Path(__file__).resolve().parent
requirements=root/'requirements.txt'
fingerprint=hashlib.sha256(requirements.read_bytes()).hexdigest()
stamp=root/'.venv'/'requirements.sha256'
if not stamp.exists() or stamp.read_text()!=fingerprint:
    subprocess.run([sys.executable,'-m','pip','install','-r',str(requirements)],check=True)
    stamp.write_text(fingerprint)
