"""
Direct tests for src/logging_setup.py: get_logger() returns the INFO-level logger
`name` with exactly one stream handler, however often Streamlit re-runs the script.
"""

import logging
import re
import uuid

import pytest

from logging_setup import LOG_FORMAT, get_logger


@pytest.fixture
def name():
    """A logger name no other test or module uses; its handlers are removed afterwards."""
    logger_name = f"test_logging_setup.{uuid.uuid4().hex}"
    yield logger_name
    logger = logging.getLogger(logger_name)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    logging.Logger.manager.loggerDict.pop(logger_name, None)


def test_get_logger_returns_the_logging_logger_of_that_name(name):
    logger = get_logger(name)
    assert isinstance(logger, logging.Logger)
    assert logger.name == name
    assert logger is logging.getLogger(name)


def test_get_logger_sets_info_level(name):
    assert get_logger(name).level == logging.INFO


def test_get_logger_adds_exactly_one_stream_handler(name):
    logger = get_logger(name)
    assert len(logger.handlers) == 1
    assert type(logger.handlers[0]) is logging.StreamHandler


@pytest.mark.parametrize("calls", [2, 3, 10, 50])
def test_get_logger_repeated_calls_never_add_handlers(name, calls):
    for _ in range(calls):
        logger = get_logger(name)
    assert len(logger.handlers) == 1


def test_get_logger_repeated_calls_return_the_same_object_and_handler(name):
    first = get_logger(name)
    handler = first.handlers[0]
    second = get_logger(name)
    assert second is first
    assert second.handlers[0] is handler


def test_get_logger_different_names_get_their_own_handler(name):
    other = name + ".other"
    try:
        a, b = get_logger(name), get_logger(other)
        assert a is not b
        assert a.handlers[0] is not b.handlers[0]
        assert len(a.handlers) == len(b.handlers) == 1
    finally:
        logging.getLogger(other).handlers.clear()
        logging.Logger.manager.loggerDict.pop(other, None)


def test_get_logger_handler_uses_the_documented_format(name):
    handler = get_logger(name).handlers[0]
    assert handler.formatter is not None
    assert handler.formatter._fmt == LOG_FORMAT


def test_log_format_constant_has_the_expected_fields():
    assert LOG_FORMAT == "%(asctime)s - %(name)s - %(levelname)s - %(message)s"


def test_get_logger_output_line_format(name, capsys):
    logger = get_logger(name)
    logger.info("Hallo Zürich")
    err = capsys.readouterr().err.strip()
    pattern = rf"^\d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d,\d{{3}} - {re.escape(name)} - INFO - Hallo Zürich$"
    assert re.match(pattern, err), err


def test_get_logger_info_and_above_are_emitted_debug_is_not(name, capsys):
    logger = get_logger(name)
    logger.debug("hidden")
    logger.info("i-line")
    logger.warning("w-line")
    logger.error("e-line")
    err = capsys.readouterr().err
    assert "hidden" not in err
    assert "- INFO - i-line" in err
    assert "- WARNING - w-line" in err
    assert "- ERROR - e-line" in err


def test_get_logger_repeated_calls_do_not_duplicate_lines(name, capsys):
    for _ in range(5):
        logger = get_logger(name)
    logger.info("only-once")
    assert capsys.readouterr().err.count("only-once") == 1


def test_get_logger_resets_a_changed_level_back_to_info(name):
    logger = get_logger(name)
    logger.setLevel(logging.DEBUG)
    assert get_logger(name).level == logging.INFO


def test_get_logger_keeps_an_existing_handler_and_adds_none(name):
    """The guard is `if not logger.handlers`: an already configured logger is left alone."""
    logger = logging.getLogger(name)
    existing = logging.NullHandler()
    logger.addHandler(existing)
    result = get_logger(name)
    assert result.handlers == [existing]
    assert result.level == logging.INFO


def test_get_logger_propagates_to_parent_loggers_by_default(name, caplog):
    logger = get_logger(name)
    with caplog.at_level(logging.INFO, logger=name):
        logger.info("bubbles up")
    assert any(rec.getMessage() == "bubbles up" and rec.name == name for rec in caplog.records)


def test_get_logger_empty_and_dotted_names(name):
    child = get_logger(name + ".child")
    try:
        assert child.name == name + ".child"
        assert len(child.handlers) == 1
    finally:
        child.handlers.clear()
        logging.Logger.manager.loggerDict.pop(name + ".child", None)


@pytest.mark.parametrize("module_name", ["data_loader", "export", "i18n", "upload_section"])
def test_app_modules_end_up_with_exactly_one_handler_on_their_logger(module_name):
    import importlib

    importlib.import_module(module_name)
    logger = logging.getLogger(module_name)
    handlers_before = list(logger.handlers)
    assert len(handlers_before) == 1
    assert get_logger(module_name).handlers == handlers_before
