# PawLife portable setup

Clone the repository or extract the entire ZIP to a writable folder such as C:\PawLife. Keep the original ZIP for distribution. Never zip a working installation. It contains local secrets, accounts and messages.

## Share one key without giving it to teammates

The host computer runs PawLife. Only that computer needs a Gemini key. On the host, use the installation steps below, or copy team_server.py next to the original app.py and use the existing environment. In PowerShell from the original PawLife-Final folder run

    .\venv\Scripts\python.exe team_server.py

For a fresh portable installation use

    .\.venv\Scripts\python.exe team_server.py

Open http://127.0.0.1:5050/ai/assistant on the host. Team mode uses a separate pawlife-team.db and the existing server .env. It runs alongside the personal app on port 5000. Register separate accounts. This mode shares the whole PawLife application and Gemini quota. Keep the host running and connected to the internet.

For remote teammates use an existing, approved, authenticated private tunnel to the host's loopback port 5050. For example, if your administrator has already provided SSH forwarding access, run this on each teammate laptop, replacing the example login and hostname with the approved ones:

    ssh -N -L 127.0.0.1:5050:127.0.0.1:5050 teamuser@host-name

Keep the terminal open and visit http://127.0.0.1:5050/ai/assistant on that laptop. Use a forwarding-only account without access to the host's files. Do not share your Windows login, API key or .env. This package does not configure SSH, firewall rules or public hosting. Do not publish Flask's development server to the internet. If private forwarding is unavailable, use independent installs below.

## Independent installation

1. Install 64-bit Python 3.12. A GitHub clone or source ZIP downloads packages on first install. The separate offline Windows x64 distribution includes all Python wheels for that version. To prefetch the wheels on Windows x64 before running the installer, use `py -3.12 -m pip download --only-binary=:all: -r windows-312.lock -d wheels`. Gemini itself requires internet access. For ONNX DLL errors install the Microsoft Visual C++ x64 runtime.
2. From the extracted PawLife folder run these PowerShell commands:

       py -3.12 install.py
       notepad .env

   If the Python launcher is absent, use python install.py with Python 3.12 on PATH. The installer creates .venv and creates .env only if missing. It can be rerun to repair an incomplete installation.
3. Set GEMINI_API_KEY in that computer's private .env using its own authorized Google AI Studio key. Keep GEMINI_MODEL=gemini-3.1-flash-lite. Leave the other example settings unchanged for local use. Save as .env, not .env.txt. Existing environment variables take precedence. Never paste credentials into the browser or a chat. Restart after editing.
4. Double-click Start-PawLife.bat or run

       .\.venv\Scripts\python.exe app.py

5. Visit http://127.0.0.1:5000/ai/assistant and register or sign in. A fresh installation starts with a new database. Press Ctrl+C in the server window to stop it.

For macOS or Linux with Python 3.12, venv and pip available, run the following. These platforms need internet for installation and compatible packages on PyPI. They have not been tested here.

    python3.12 install.py
    # Edit .env locally as described above.
    .venv/bin/python app.py

## Verify Gemini

The optional check sends three public questions to Gemini and consumes API quota. It uses no personal records. Run on the server:

    .\.venv\Scripts\python.exe check_chat.py

Expect a feline answer, a different canine answer and a follow-up identifying dogs. For a browser check, start a new chat and ask the same questions. A selected pet and recent messages can be sent to Google. Avoid sensitive information. Review medical information with a veterinarian.

Missing key means the server needs configuration. For permission errors check API access and key restrictions. For quota errors wait for the project limit to reset. For timeouts check connectivity and use Retry. If port 5000 or 5050 is busy, close the previous PawLife instance on that port. Independent installations have separate accounts, chat histories and keys.
