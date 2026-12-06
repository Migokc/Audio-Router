"""Common file-track time, converted to each track's own sample rate."""


def duration(players):
    return max((player.duration_sec for player in players), default=0.0)


def seek_players(players, seconds):
    for player in players:
        player.seek_to_frame(round(max(0, min(seconds, player.duration_sec)) * player._sr))
