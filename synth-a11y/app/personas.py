"""Fixed, documented baseline profiles. The optional LLM currently writes summaries,
NOT personas or autonomous actions. These are testing approximations, not real users.
"""
PERSONAS = [
    {
        "id": "keyboard",
        "name": "Keyboard-only navigation",
        "needs": "Tab/Shift+Tab focus, semantic controls and keyboard-reachable destinations",
        "method": "Playwright presses Tab and records actual browser focus movement.",
    },
    {
        "id": "screen_reader",
        "name": "Screen-reader compatibility",
        "needs": "Meaningful names, form labels, headings and document language",
        "method": "Static DOM and accessible-name heuristics; not an actual screen reader.",
    },
    {
        "id": "low_vision",
        "name": "Low vision and reflow",
        "needs": "Readable and reflowing content at narrow equivalent viewport",
        "method": "Checks horizontal overflow at 640px as a coarse reflow heuristic.",
    },
]
