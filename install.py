from pathlib import Path
import sys, subprocess, os, venv, platform

root = Path(__file__).resolve().parent
os.chdir(root)
win = sys.platform == "win32"
windows312 = win and sys.version_info[:2] == (3, 12) and platform.machine().lower() in ("amd64", "x86_64") and sys.maxsize > 2**32
if sys.version_info < (3, 11):
    sys.exit("Install 64-bit Python 3.12 and run setup again.")
env = root / ".venv"
python = env / ("Scripts/python.exe" if win else "bin/python")
if not python.exists():
    venv.create(env, with_pip=True)
cmd = [str(python), "-m", "pip", "--disable-pip-version-check"]
if windows312 and any(Path("wheels").glob("*.whl")):
    subprocess.run(cmd + ["install","--no-index","--find-links=wheels","-r","windows-312.lock"], check=True)
else:
    print("Using online dependency installation for this platform.")
    subprocess.run(cmd + ["install", "-r", "windows-312.lock" if windows312 else "requirements.txt"], check=True)
subprocess.run(cmd + ["check"], check=True)
if not Path(".env").exists():
    with open(".env","xb") as f:
        f.write(Path(".env.example").read_bytes())
    if not win:
        os.chmod(".env",0o600)
print("Ready. Configure the server key in .env if needed. See START-HERE.md.")
