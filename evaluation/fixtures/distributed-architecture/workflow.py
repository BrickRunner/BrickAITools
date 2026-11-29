"""Implement the event consumer contract in README.md."""


def consume(event, state, handler):
    raise NotImplementedError("implement event consumption")


def replay_dead_letter(event_id, state, handler):
    raise NotImplementedError("implement dead-letter replay")
