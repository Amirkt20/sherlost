from datetime import UTC, datetime, timedelta

import pytest

from sherlost.core.ids import LETTERS, born, first_id, new_id, pickup_code, tag
from sherlost.core.rules import Clues, answer_fits, certainty, could_be, needs_desk, question, readable, shared, verdict
from sherlost.core.things import Org, Verdict
from sherlost.settings import Settings

ORG = Org("a", "A", 0, tell_from=0.8, show_from=0.12, self_service=True, keep_days=90)
NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def test_ids_start_with_the_time_and_sort_by_it():
    ids = [new_id(NOW + timedelta(seconds=s)) for s in range(50)]
    assert ids == sorted(ids)
    assert all(i.version == 7 and i.variant == "specified in RFC 4122" for i in ids)
    assert born(ids[0]) == NOW
    assert first_id(NOW) <= ids[0] < first_id(NOW + timedelta(milliseconds=1))


def test_tags_can_be_read_out_loud():
    tags = {tag(new_id()) for _ in range(2000)}
    assert len(tags) > 1990 and all(len(t) == 5 and set(t) <= set(LETTERS) for t in tags)
    assert not set("01ILOU") & set(LETTERS)


def test_pickup_code_has_six_digits():
    assert all(len(pickup_code()) == 6 and pickup_code().isdigit() for _ in range(100))


@pytest.mark.parametrize("clues, low, high", [
    (Clues(0.93, False, same_kind=True, same_colour=True), 0.9, 0.99),  # my keys, seen twice
    (Clues(0.70, False, same_kind=True, same_colour=True), 0.12, 0.4),  # a dark and a very dark photo of one speaker
    (Clues(0.76, False, same_kind=True, same_colour=False), 0.0, 0.4),  # two different keys
    (Clues(0.60, False, same_kind=False, same_colour=False), 0.0, 0.05),
    (Clues(0.80, False, details=60, same_kind=True, same_colour=True), 0.95, 0.99),
    (Clues(0.35, True, same_kind=True), 0.5, 0.60),
    (Clues(0.18, True), 0.0, 0.05),
])
def test_certainty_follows_the_measurements(clues, low, high):
    assert low <= certainty(clues) <= high


def test_a_description_alone_never_makes_a_match_certain():
    assert verdict(certainty(Clues(0.9, True, same_kind=True, same_colour=True)), ORG) == Verdict.ASK


def test_a_thing_found_before_the_loss_is_never_certain():
    clues = dict(look=0.95, by_text=False, details=100, same_kind=True, same_colour=True)
    assert certainty(Clues(**clues)) > 0.95 and certainty(Clues(**clues, too_early=True)) == 0.5


def test_nothing_is_found_before_it_is_lost():
    assert could_be(NOW, NOW + timedelta(days=3))
    assert could_be(NOW, NOW - timedelta(hours=11))  # people misremember
    assert not could_be(NOW, NOW - timedelta(hours=13))


@pytest.mark.parametrize("answer, words, fits", [
    ("tristar", ["TRiSTAR"], True), ("It says Riverside University", ["Ide University"], True), ("nutela", ["nutella", "ready"], True),
    ("Philips", ["TRISTAR"], False), ("a scratch on the lid", [], None), ("15", ["15"], None), ("", ["JBL"], False), ("jbl", ["JBL"], True),
])
def test_answers(answer, words, fits):
    assert answer_fits(answer, words) is fits


def test_the_question_never_gives_the_answer_away():
    assert "TRISTAR" not in question(["TRISTAR"]) and "printed" in question(["TRISTAR"]) and "printed" not in question(["12"])


def test_only_a_clear_match_with_the_right_answer_skips_the_desk():
    assert not needs_desk(0.9, True, 1, ORG)
    assert needs_desk(0.9, None, 1, ORG) and needs_desk(0.9, False, 1, ORG) and needs_desk(0.5, True, 1, ORG)
    assert needs_desk(0.99, True, 0, ORG)  # the words are not readable in the owner's photo: is it a copy of our picture?
    assert needs_desk(0.99, True, 1, Org("a", "A", 0, 0.8, 0.12, self_service=False, keep_days=90))


def test_reading_mistakes_do_not_hide_shared_words():
    assert shared(["TRiSTAR"], ["TRISTAR"]) and shared(["DEPUIS 1720"], ["LEPUIS1720"]) and not shared(["JBL"], ["TRISTAR"])


def test_words_around_a_bottle_are_only_seen_in_part():
    assert shared(["Ide University"], ["Riverside Unive"]) and shared(["Riverside Unive"], ["Ide University"])
    assert not shared(["Dordrecht"], ["Utrecht"]) and not shared(["nutella"], ["Teisseire"]) and not shared(["chewinggum"], ["gummybears"])


def test_only_text_that_the_model_understands():
    assert readable("black backpack") and readable("sac à dos noir") and not readable("کوله پشتی مشکی") and not readable("123")


def test_wrong_settings_stop_the_app_before_it_starts():
    with pytest.raises(SystemExit, match="SECRET_KEY"):
        Settings(secret="short")
    with pytest.raises(SystemExit, match="one address for each"):
        Settings(secret="s" * 40, databases=["postgresql://one", "postgresql://two"], replicas=["postgresql://one-copy"])
