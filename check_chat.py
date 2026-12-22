"""Live Gemini check without opening the application database."""
import config
from services import chat_service, gemini

def main():
    if not config.GEMINI_API_KEY:
        raise SystemExit("Missing GEMINI_API_KEY. Set it on the server and restart.")
    print("Server key loaded. Model:", config.GEMINI_MODEL)
    history = []
    for q in ("Which are the types in cat blood?", "Which are the types in dog blood?",
              "Which species was my last question about? Answer in one word."):
        try:
            result = chat_service.answer(q, history)
        except gemini.Failure as e:
            raise SystemExit("Gemini request failed: " + e.code) from None
        reply = result["reply"]
        if result["source"] != "gemini" or not reply or (history and reply == history[-1]["content"]):
            raise SystemExit("Unexpected or repeated reply.")
        print(q, reply, sep="\n")
        history.extend([dict(role="user",content=q),dict(role="assistant",content=reply)])
    print("Three Gemini responses received. Review the answers above for relevance.")

if __name__ == "__main__":
    main()
