"""Scripted plays: deterministic runs through the game, for the screenshot
suite (tests/), the coverage tracer (tools/trace.py) and the lag report
(tools/lag.py).

A play starts from power-on, picks 1 TURTLE or 2 TURTLES A on the title,
chooses the turtles, skips the intro story with Start while poking the stage
index (game.STAGE), then plays with seeded random input: mostly walking
right and attacking (B) and jumping (A), with more varied moves when the
stage stops progressing. It cheats, so that the run does not depend on
dying: every few frames it writes full health (game.HP_P1/HP_P2) and 3 lives
(game.LIVES_P1/LIVES_P2) for the players in the game. Start is only pressed
where the game is not playing (game.PLAY_STATE != 14: the story between
stages), never in a stage (it pauses).

The input script advances with the game's own frames (game.GAME_FRAME,
incremented only by the NMI's full path), not with the emulated ones: when
the game lags, the held buttons stay for the next game frame. So the game
sees the same inputs whether or not a frame lags (and a rebuilt ROM whose
timing differs plays the same game).

    from tools.emu import plays, retro
    c = retro.Console(rom)
    for played in plays.run(c, plays.PLAYS["stage2_2p"], every=600):
        ...                     # called every 600 game frames
"""
import random

from . import game

MOVES = [("right",), ("right", "b"), ("right", "b"), ("right", "a"), ("right", "up", "b"),
         ("right", "down", "b"), ("right", "up"), ("right", "down"), ("b",), ("left", "b"),
         ("up", "b"), ("down", "b"), ("a", "b"), ("right", "a", "b")]
# The plays push in one direction at a time (with random attacks and
# jumps): every CHECK_EVERY game frames, if the stage's progress
# (game.PROGRESS, game.PROGRESS_SUB) did not grow twice in a row, the next
# direction of DIRS is tried (never left: the stages go right, up or down). One move in RANDOM_SHARE is any of MOVES instead.
DIRS = [("right",), ("right", "up"), ("right", "down"), ("up",), ("down",)]
ACTIONS = [(), ("b",), ("b",), ("b",), ("a",), ("a", "b")]
CHECK_EVERY = 150
RANDOM_SHARE = 5
START_EVERY = 30        # game frames between Start presses outside the stages


class Play:
    def __init__(self, name, stage, frames, seed, players=1, menu=None, stop_at_stage=None):
        self.name = name
        self.stage = stage            # 1-based
        self.frames = frames          # game frames of play (after the stage is reached)
        self.seed = seed
        self.players = players
        self.menu = menu              # title entry; default 0 (1P) or 1 (2 TURTLES A)
        self.stop_at_stage = stop_at_stage   # stop when this stage (1-based) is playing

    def __repr__(self):
        return "Play(%s)" % self.name


PLAYS = {p.name: p for p in [
    Play("stage1", 1, 40000, 11, stop_at_stage=2),
    Play("stage2", 2, 40000, 21, stop_at_stage=3),
    Play("stage3", 3, 40000, 31, stop_at_stage=4),
    Play("stage4", 4, 40000, 41, stop_at_stage=5),
    Play("stage5", 5, 40000, 51, stop_at_stage=6),
    Play("stage6", 6, 40000, 61, stop_at_stage=7),
    Play("stage7", 7, 40000, 71, stop_at_stage=8),
    Play("stage8", 8, 60000, 81),
    Play("stage1_2p", 1, 40000, 12, players=2, stop_at_stage=2),
    Play("stage2_2p", 2, 40000, 22, players=2, stop_at_stage=3),
    Play("stage3_2p", 3, 30000, 32, players=2, stop_at_stage=4),
    Play("stage2_2pb", 2, 12000, 23, players=2, menu=2),
]}


def cheat(c, players):
    c.write_ram(game.HP_P1, game.HP_FULL)
    c.write_ram(game.LIVES_P1, 3)
    if players > 1:
        c.write_ram(game.HP_P2, game.HP_FULL)
        c.write_ram(game.LIVES_P2, 3)


def _hold(c, move, port, frame):
    # A and B are tapped (4 frames on, 4 off): holding them attacks/jumps once
    c.hold(*[b for b in move if not (b in ("a", "b") and frame % 8 >= 4)], port=port)


def progress(c):
    """How far the stage has advanced: the section counter and the position
    in the section (both only grow while a stage advances)."""
    return c.peek(game.PROGRESS) << 8 | c.peek(game.PROGRESS_SUB)


def run(c, play, every=600, on_frame=None):
    """Plays `play` on a fresh Console; yields the number of game frames
    played every `every` of them. `on_frame(c)`, if given, is called after
    every emulated frame (the lag report reads the timing log there)."""
    game.start_game(c, stage=play.stage, players=play.players, menu=play.menu)
    ports = (0, 1) if play.players > 1 else (0,)
    rng = random.Random(play.seed)
    left, chunk, played, idle = 0, 0, 0, 0
    moves = {}
    counter = c.peek(game.GAME_FRAME)
    direction, best, stage, fails = 0, -1, None, 0
    while played < play.frames:
        playing = c.peek(game.PLAY_STATE) == game.PLAY_STATE_PLAYING
        if playing and c.peek(game.STAGE) != stage:
            stage = c.peek(game.STAGE)
            direction, best = 0, -1
            if play.stop_at_stage and stage == play.stop_at_stage - 1:
                break
        if not playing:
            # the story between stages: Start skips it
            for port in ports:
                c.hold(port=port)
            if idle % START_EVERY == 0:
                c.hold("start")
            moves, left = {}, 0
        elif left == 0:
            moves = {}
            for port in ports:
                if rng.randrange(RANDOM_SHARE) == 0:
                    moves[port] = rng.choice(MOVES)
                else:
                    moves[port] = DIRS[direction] + rng.choice(ACTIONS)
            left = rng.randint(4, 24)
            chunk = 0
            cheat(c, play.players)
        for port, mv in moves.items():
            _hold(c, mv, port, chunk)
        c.run(1)
        if on_frame:
            on_frame(c)
        now = c.peek(game.GAME_FRAME)
        if now != counter:
            counter = now
            played += 1
            if playing:
                chunk += 1
                left -= 1
                idle = 0
            else:
                idle += 1
            if playing and played % CHECK_EVERY == 0:
                cur = progress(c)
                if cur > best:
                    best, fails = cur, 0
                else:
                    fails += 1
                    if fails % 2 == 0:
                        direction = (direction + 1) % len(DIRS)
            if played % every == 0:
                yield played
    for port in ports:
        c.hold(port=port)
