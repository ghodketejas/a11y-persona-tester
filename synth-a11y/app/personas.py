"""Fixed, documented baseline profiles. The optional LLM currently writes summaries,
NOT personas or autonomous actions. These are testing approximations, not real users.
"""
PERSONAS = [
    {
        "id": "keyboard",
        "name": "Keyboard-only navigation",
        "needs": "Tab/Shift+Tab focus, semantic controls and keyboard-reachable destinations",
        "method": (
            "Playwright presses Tab/Shift+Tab, records focus order and visible-focus "
            "hints, and runs bounded Enter activation only on controlled fixtures."
        ),
    },
    {
        "id": "screen_reader",
        "name": "Screen-reader compatibility",
        "needs": "Meaningful names, form labels, headings and document language",
        "method": (
            "Legacy DOM heuristics plus axe-core rules and Playwright aria_snapshot. "
            "Not an actual screen reader."
        ),
    },
    {
        "id": "low_vision",
        "name": "Low vision and reflow",
        "needs": "Readable and reflowing content at narrow equivalent viewport",
        "method": (
            "Checks horizontal overflow at 640px (historical) and 320 CSS px "
            "(WCAG 1.4.10-relevant heuristic). Not a full low-vision simulation."
        ),
    },
]
