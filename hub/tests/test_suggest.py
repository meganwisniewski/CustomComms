"""Tests for the suggested-reply prompt building and parsing (no network)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.suggest import DEFAULT_MODEL, build_user_prompt, model, parse_suggestions  # noqa: E402


def test_build_prompt_includes_samples_and_convo():
    p = build_user_prompt(
        "Alex",
        [{"from_me": False, "text": "hi"}, {"from_me": True, "text": "hey!"}],
        ["yo", "sounds good"],
    )
    assert "HOW I WRITE" in p
    assert "- yo" in p and "- sounds good" in p
    assert "Alex: hi" in p
    assert "Me: hey!" in p
    assert "Draft my reply to Alex's last message." in p


def test_build_prompt_includes_steer_when_given():
    p = build_user_prompt("Alex", [{"from_me": False, "text": "hi"}], [], steer="politely decline")
    assert "WHAT I WANT THE REPLY TO DO (follow this, in my voice): politely decline" in p


def test_build_prompt_omits_steer_when_blank():
    p = build_user_prompt("Alex", [{"from_me": False, "text": "hi"}], [], steer="   ")
    assert "WHAT I WANT THE REPLY TO DO" not in p


def test_build_prompt_without_samples_falls_back_to_them():
    p = build_user_prompt("", [{"from_me": False, "text": "hi"}], [])
    assert "HOW I WRITE" not in p
    assert "them: hi" in p


def test_parse_strips_bullets_quotes_dedupes_and_caps():
    text = '- "Sounds good!"\n* Sounds good!\n• On my way\nSee you soon\nSee you soon\nx1\nx2'
    out = parse_suggestions(text)
    assert out[0] == "Sounds good!"
    assert "On my way" in out
    assert out.count("Sounds good!") == 1  # quotes/bullets normalized, then deduped
    assert len(out) <= 3


def test_parse_empty_and_whitespace():
    assert parse_suggestions("") == []
    assert parse_suggestions("   \n  ") == []


def test_model_env_override():
    os.environ.pop("SUGGEST_MODEL", None)
    assert model() == DEFAULT_MODEL
    os.environ["SUGGEST_MODEL"] = "claude-sonnet-5-5"
    assert model() == "claude-sonnet-5-5"
    os.environ.pop("SUGGEST_MODEL", None)


def test_build_prompt_dates_messages_and_flags_old_ones():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 25, 22, 0, tzinfo=timezone.utc)  # Dec 25, 2pm Pacific
    oct27 = int(datetime(2026, 10, 27, 20, 0, tzinfo=timezone.utc).timestamp() * 1000)
    thread = [{"from_me": False, "text": "I'm off Monday and Wednesday next week", "date": oct27}]
    p = build_user_prompt("Sky", thread, [], now=now, tz_offset_minutes=-480)
    assert "TODAY: Friday, December 25, 2026" in p
    assert "[Oct 27] Sky: I'm off Monday and Wednesday next week" in p
    assert "Sky's last message was sent 2 months ago, on October 27." in p


def test_build_prompt_recent_message_has_no_gap_note_and_local_date():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 26, 3, 0, tzinfo=timezone.utc)   # still Dec 25 in Pacific
    msg = int(datetime(2026, 12, 26, 2, 0, tzinfo=timezone.utc).timestamp() * 1000)
    p = build_user_prompt("Sky", [{"from_me": False, "text": "hi", "date": msg}], [], now=now, tz_offset_minutes=-480)
    assert "TODAY: Friday, December 25, 2026" in p and "[Dec 25] Sky: hi" in p
    assert "NOTE:" not in p


def test_system_prompt_mentions_dates():
    from app.suggest import SYSTEM
    assert "TODAY" in SYSTEM and "already passed" in SYSTEM


if __name__ == "__main__":
    for _name, _fn in sorted(globals().items()):
        if _name.startswith("test_") and callable(_fn):
            _fn()
            print(f"ok: {_name}")
    print("ALL SUGGEST TESTS PASSED")
