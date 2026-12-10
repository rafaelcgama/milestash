"""Answers to a site's "confirm it's you" question, sent from the app's own boxes: only what's
expected reaches the hidden Chrome."""

import pytest

from milestash.sign_in_view import SignInView


def test_answers_are_checked_and_rebuilt():
    view = SignInView("United Airlines")
    view.send(
        [
            {"kind": "choose", "choice": 1, "extra": "dropped"},
            {"kind": "code", "code": " 123-456 "},
            {"kind": "resend", "anything": 1},
        ]
    )
    assert view.take() == [
        {"kind": "choose", "choice": 1},
        {"kind": "code", "code": "123456"},
        {"kind": "resend"},
    ]


@pytest.mark.parametrize(
    "event",
    [
        {"kind": "choose", "choice": -1},
        {"kind": "choose", "choice": 6},
        {"kind": "choose", "choice": True},
        {"kind": "choose", "choice": "1"},
        {"kind": "code", "code": ""},
        {"kind": "code", "code": "1" * 13},
        {"kind": "code", "code": "12<34"},
        {"kind": "code", "code": "١٢٣٤"},
        {"kind": "code", "code": 123456},
    ],
)
def test_anything_else_is_turned_down(event):
    with pytest.raises(ValueError):
        SignInView("United Airlines").send([event])


def test_the_window_sees_each_new_question_once():
    view = SignInView("American Airlines")
    first = view.status()
    view.ask({"kind": "choose", "choices": ["Text to *******60"], "remember": False})
    asked = view.status(after=first["version"])
    assert asked["question"] == {"kind": "choose", "choices": ["Text to *******60"], "remember": False, "number": 1}

    # The same question again changes nothing; a new one gets a new number.
    view.ask({"kind": "choose", "choices": ["Text to *******60"], "remember": False})
    assert view.status()["version"] == asked["version"]
    view.ask({"kind": "code", "sent": "Text to *******60"})
    assert view.status()["question"]["number"] == 2

    view.end(done=True)
    assert view.status()["question"] is None
