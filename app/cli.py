"""Terminal chat with the agent: `python -m app.cli`. Type "exit" to quit.

Keeps the conversation history between questions, so follow-ups ("And Chicago?") work.
"""
from app.agent import run_turn


def show(result) -> None:
    a = result.answer
    print(f"\n{a.answer}\n")
    print(f"Confidence: {a.confidence}")
    if a.key_figures:
        print("Key figures:")
        for f in a.key_figures:
            print(f"  - {f.label}: {f.value:g} {f.unit}")
    print("Assumptions:")
    for line in a.assumptions:
        print(f"  - {line}")
    # Written by our code from tool outputs, not by the AI: shown separately on purpose.
    if result.data_caveats:
        print("System data notes (not AI-generated):")
        for line in result.data_caveats:
            print(f"  - {line}")
    if result.tool_calls:
        print("Tools used: " + ", ".join(f"{c.name}({c.input})" for c in result.tool_calls))
    print()


def main() -> None:
    print('Weather Risk Intelligence Agent. Ask about hub weather risk; type "exit" to quit.')
    history = []
    while True:
        try:
            message = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if message.lower() in ("exit", "quit"):
            break
        if not message:
            continue
        try:
            result = run_turn(history, message)
        except RuntimeError as e:  # LLM unreachable: report and let the user try again
            print(f"Error: {e}\n")
            continue
        history = result.history
        show(result)


if __name__ == "__main__":
    main()
