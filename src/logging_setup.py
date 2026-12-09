"""
ZHAW MSc Psychology - Timetable Planner (Logging helper)
Description: One place for the "module-owned logger with a guarded handler"
pattern that every module of this app uses.

Streamlit re-executes the app script on every user interaction. A logger is
a process-wide singleton, so a handler added on every run would register a
second, third, ... handler and print each line several times; the
`if not logger.handlers` guard prevents that. Log output only ever reaches the
terminal running `streamlit run` (never the browser) - see README.md "Logging".
"""

import logging

LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


def get_logger(name: str) -> logging.Logger:
    """The INFO-level logger `name`, with exactly one stream handler however often this is called."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logger.addHandler(handler)
    return logger
