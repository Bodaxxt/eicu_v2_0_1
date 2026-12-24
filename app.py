"""
ICU Guard v5.0 — Application Root Entry Point
Launches the research-prototype dashboard locally. Not for clinical use.
"""

from dashboard.app import main

if __name__ in {"__main__", "__mp_main__"}:
    main()
