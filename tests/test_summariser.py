from usr.plugins.ciq_audit_trail.helpers.summariser import summarise


def test_summarise_returns_empty_for_none() -> None:
    assert summarise(None, 20) == ""


def test_summarise_preserves_short_text() -> None:
    assert summarise("hello world", 20) == "hello world"


def test_summarise_truncates_on_word_boundary_when_possible() -> None:
    assert summarise("alpha beta gamma delta", 15) == "alpha beta..."
