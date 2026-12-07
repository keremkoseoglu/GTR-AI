#!/usr/bin/env python3
"""kk-gtr: random practice workout generator.

A port of Guitar Training Remote (github.com/keremkoseoglu/Guitar-Training-Remote)
without the GUI and the Mac app integrations. Standard library only.

Usage examples:
    python3 gtr.py                          # full workout, random instrument
    python3 gtr.py --instrument bass        # any instrument of the bass family
    python3 gtr.py --instrument StingRay --count 6
    python3 gtr.py --one                    # one random exercise (for swapping)
    python3 gtr.py --one small_window       # one exercise of a given id
    python3 gtr.py --list                   # exercise catalog
"""

import argparse
import copy
import json
import random
import re
import sys
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"

# Category -> category group, as in practice/practice_category.py
CATEGORY_GROUP = {
    "UNDEFINED": "UNDEFINED",
    "RIGHT_HAND": "TECHNIQUE",
    "LEFT_HAND": "TECHNIQUE",
    "SPEED": "TECHNIQUE",
    "THEORY": "THEORY",
    "DEXTERITY": "DEXTERITY",
    "PERFORMANCE": "PERFORMANCE",
    "TIMING": "PERFORMANCE",
    "EDUCATION": "EDUCATION",
}
GROUP_ORDER = ["UNDEFINED", "TECHNIQUE", "THEORY", "DEXTERITY", "PERFORMANCE", "EDUCATION"]

FRET_FINGERS = [(1, "Index"), (2, "Middle"), (3, "Ring"), (4, "Pinky")]
WRAPPER_IDS = ("fingers_234", "artificial_octave")


# --------------------------------------------------------------------------- model

class Step:
    def __init__(self, main, sub="", bpm=None, block=False):
        self.main = main
        self.sub = sub
        self.bpm = bpm
        self.block = block or "\n" in sub  # sub is shown as a code block (e.g. a finger grid)

    def as_dict(self):
        return {"main": self.main, "sub": self.sub, "bpm": self.bpm}


class Exercise:
    def __init__(self, title, description, steps, category, link=None, exercise_id=""):
        self.title = title
        self.description = description
        self.steps = steps
        self.category = category
        self.link = link
        self.exercise_id = exercise_id

    @property
    def group(self):
        return CATEGORY_GROUP.get(self.category, "UNDEFINED")

    def as_dict(self):
        return {
            "id": self.exercise_id,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "group": self.group,
            "link": self.link,
            "steps": [step.as_dict() for step in self.steps],
        }


# --------------------------------------------------------------------------- theory

class Theory:
    """Random pickers, ported from music_theory/*, body/* and performance/*."""

    def __init__(self, config):
        self.config = config

    # notes
    def note(self):
        return random.choice(self.config["notes"])

    def notes(self, count, same_shift=False):
        output = []
        shift = ""
        pool = list(self.config["notes"])
        for _ in range(count):
            if not pool:
                break
            while True:
                index = random.randint(0, len(pool) - 1)
                candidate = pool[index]
                if same_shift:
                    note_shift = "b" if "b" in candidate else "#" if "#" in candidate else ""
                    if shift == "":
                        shift = note_shift
                    elif note_shift not in ("", shift):
                        continue
                pool.pop(index)
                output.append(candidate)
                break
        return output

    def whole_step_pair(self):
        first = self.note()
        candidates = self.config["sharpy_notes"] if "#" in first else self.config["flatty_notes"]
        second = candidates[(candidates.index(first) + 2) % len(candidates)]
        return [first, second]

    # key signatures
    def key_signature(self):
        return random.choice(self.config["key_signatures"])

    def key_note(self):
        return self.key_signature()[random.choice(["major", "minor"])]

    def relative_note(self, relative):
        while True:
            candidate = self.key_note()
            if "b" not in candidate and "#" not in candidate:
                return candidate
            if "b" in relative:
                if "b" in candidate:
                    return candidate
            elif "#" in relative:
                if "#" in candidate:
                    return candidate
            else:
                return candidate

    # chords
    def chord(self):
        return self.key_note() + random.choice(self.config["chord_types"])

    def chords(self, count, different_roots=False):
        output = []
        roots = []
        attempts = 0
        while len(output) < count and attempts < 100:
            attempts += 1
            root = self.key_note()
            if different_roots and root in roots:
                continue
            output.append(root + random.choice(self.config["chord_types"]))
            roots.append(root)
        return output

    # modes and scales
    def mode_name(self):
        return random.choice(self.config["modes"])["mode"]

    def mode(self):
        return f"{self.note()} {self.mode_name()}"

    def modes(self, count):
        return [self.mode() for _ in range(count)]

    scale = mode
    scales = modes

    # degrees
    def degree(self, limit_octave=False, exclude_unison=False, min_degree=0):
        while True:
            value = random.choice(self.config["degrees"])
            if exclude_unison and value in (1, 8):
                continue
            if limit_octave and value > 7:
                continue
            if value < min_degree:
                continue
            return value

    def degrees(self, count, **kwargs):
        return [self.degree(**kwargs) for _ in range(count)]

    @staticmethod
    def chord_tones(count):
        return random.sample([1, 3, 5, 7], count)

    # misc
    def bpm(self):
        low, high = self.config["bpm_range"]
        return random.randint(low, high)

    def advice(self):
        advices = self.config.get("advices", [])
        return random.choice(advices) if advices else ""

    @staticmethod
    def chord_position():
        return random.choice([1, 3, 5])

    @staticmethod
    def position():
        return random.randint(1, 7)

    @staticmethod
    def fret(low=4, high=12):
        return random.randint(low, high)

    def style(self):
        return random.choice(self.config["styles"])

    def improvs(self, count):
        pool = list(self.config["improvs"])
        random.shuffle(pool)
        return pool[:count]

    def right_hand_technique(self):
        return random.choice(self.config["right_hand_exercises"])


def join(items, separator=" | "):
    return separator.join(str(item) for item in items)


def is_instrument(instrument):
    return instrument["kind"] == "instrument"


def has_strings(instrument):
    return is_instrument(instrument) and instrument["strings"] > 0


def is_bass(instrument):
    return instrument.get("family") == "bass" or "Bass" in instrument["type"]


# --------------------------------------------------------------------------- registry

REGISTRY = {}


def exercise(exercise_id, category):
    def decorator(function):
        REGISTRY[exercise_id] = {"category": category, "function": function, "custom": False}
        return function
    return decorator


class Generator:
    def __init__(self, config):
        self.config = config
        self.t = Theory(config)
        self.selection = config["practice_selection"]
        self._register_custom_exercises()

    # -- helpers
    def make(self, exercise_id, quantity, instrument):
        entry = REGISTRY[exercise_id]
        try:
            result = entry["function"](self, quantity, instrument)
        except Exception:  # an exercise failing must never break the workout
            return None
        if result is not None:
            result.exercise_id = exercise_id
        return result

    def step_count(self):
        return random.randint(1, self.selection["max_steps_per_exercise"])

    def disabled_ids(self):
        return {normalize_id(item) for item in self.selection.get("dont_select", [])}

    def pool_ids(self, exclude=()):
        disabled = self.disabled_ids()
        return [i for i in REGISTRY if i not in disabled and i not in exclude]

    def random_from_pool(self, instrument, exclude=()):
        ids = self.pool_ids(exclude)
        random.shuffle(ids)
        for exercise_id in ids:
            result = self.make(exercise_id, self.step_count(), instrument)
            if result is not None:
                return result
        return None

    # -- metronome (practice/metronome.py)
    def metronome_bpm(self, entry):
        bpm = self.t.bpm()
        name = entry["exercise"]
        if len(name) <= 5 and name[:1] in ("1", "2", "3", "4") and bpm > 100:
            bpm = round(bpm / 2)
        limits = self.config.get("metronome_app", {"min": 28, "max": 300})
        zero_mod = entry.get("zero_mod", 0)
        if entry.get("external", False):
            if zero_mod == 0:
                bpm = min(max(bpm, limits["min"]), limits["max"])
            else:
                min_bpm = limits["min"] * zero_mod
                if bpm < min_bpm:
                    bpm += min_bpm
                while bpm % zero_mod != 0:
                    bpm += 1
                bpm = min(bpm, limits["max"])
        elif zero_mod != 0:
            while bpm % zero_mod != 0:
                bpm += 1
        return bpm

    def metronome(self, quantity):
        steps = []
        used = []
        step_total = 0
        iterations = 0
        while step_total < quantity and iterations < 99:
            iterations += 1
            entry = random.choice(self.config["metronome_exercises"])
            if entry in used:
                continue
            used.append(entry)
            bpm = self.metronome_bpm(entry)
            steps.append(Step(entry["exercise"], "", bpm))
            step_total += entry.get("step_count", 1)
        return Exercise("Metronome", "Run the following exercise", steps, "TIMING")

    # -- custom template exercises (config.json -> custom_exercises)
    def _register_custom_exercises(self):
        for spec in self.config.get("custom_exercises", []):
            exercise_id = spec["id"]

            def function(gen, quantity, instrument, spec=spec):
                return gen.custom_exercise(spec, quantity, instrument)

            REGISTRY[exercise_id] = {
                "category": spec.get("category", "UNDEFINED").upper(),
                "function": function,
                "custom": True,
            }

    def custom_exercise(self, spec, quantity, instrument):
        if not meets_requirements(spec.get("requires", {}), instrument):
            return None
        steps_spec = spec.get("steps", {})
        count = steps_spec.get("count", "random")
        if isinstance(count, int):
            quantity = count
        steps = []
        for _ in range(quantity):
            main = self.render(steps_spec.get("main", ""))
            sub = self.render(steps_spec.get("sub", ""))
            bpm = self.t.bpm() if steps_spec.get("bpm") else None
            steps.append(Step(main, sub, bpm))
        return Exercise(
            self.render(spec.get("title", spec["id"])),
            self.render(spec.get("subtitle", "")),
            steps,
            spec.get("category", "UNDEFINED").upper(),
            link=spec.get("link"),
            exercise_id=spec["id"],
        )

    def render(self, template):
        return re.sub(r"\{([a-z_]+)(?::([^}]*))?\}", lambda m: self._token(m.group(1), m.group(2)), template)

    def _token(self, name, arg):
        t = self.t

        def amount(default=1):
            if not arg:
                return default
            if "-" in arg:
                low, high = arg.split("-", 1)
                return random.randint(int(low), int(high))
            return int(arg)

        simple = {
            "note": t.note, "chord": t.chord, "mode": t.mode, "scale": t.scale,
            "bpm": t.bpm, "advice": t.advice, "position": t.position,
            "chord_position": t.chord_position, "fret": t.fret, "style": t.style,
            "key": t.key_note, "technique": t.right_hand_technique,
        }
        if name in simple:
            return str(simple[name]())
        if name == "notes":
            return join(t.notes(amount(), same_shift=True))
        if name == "chords":
            return join(t.chords(amount()))
        if name == "modes" or name == "scales":
            return join(t.modes(amount()))
        if name == "degree":
            return str(t.degree())
        if name == "degrees":
            return join(t.degrees(amount()), ", ")
        if name == "chord_tones":
            return join(t.chord_tones(min(amount(), 4)), " ")
        if name == "improv":
            return t.improvs(1)[0]
        if name == "pick":
            return str(random.choice(self.config[arg]))
        if name == "choice":
            return random.choice(arg.split("|"))
        if name == "int":
            return str(amount())
        return "{" + name + (":" + arg if arg else "") + "}"


def meets_requirements(requires, instrument):
    if "kind" in requires and instrument["kind"] != requires["kind"]:
        return False
    if instrument["strings"] < requires.get("min_strings", 0):
        return False
    if "types" in requires and instrument["type"] not in requires["types"]:
        return False
    if "family" in requires and instrument.get("family") != requires["family"]:
        return False
    return True


def normalize_id(value):
    return value.split(".")[-1]


# --------------------------------------------------------------------------- exercises
# One function per practice/*.py class. Titles and texts are kept as in the app.

@exercise("accents", "RIGHT_HAND")
def accents(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    pool = [str(i) for i in range(1, g.config["max_accent_notes"] + 1)]
    chosen = sorted(random.sample(pool, random.randint(1, len(pool) - 1)), key=int)
    support = random.choice([
        "interval", "lazy_fingers", "notes_on_fretboard", "notes_on_strings",
        "scale_degree_sequence", "scale_dexterity", "arpeggio", "left_permutation",
    ])
    if support == "notes_on_strings":
        output = notes_on_strings(g, quantity, instrument, min_note_count=max(int(a) for a in chosen))
    else:
        output = g.make(support, quantity, instrument)
    if output is None:
        return None
    output.title = "Accents"
    output.description += f"\nwith > on: {' '.join(chosen)}"
    output.category = "RIGHT_HAND"
    return output


@exercise("anchor_note", "DEXTERITY")
def anchor_note(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    t = g.t
    steps = []
    if random.randint(0, 1) == 0:
        steps.append(Step("random song", t.advice()))
    else:
        for note in t.notes(quantity, same_shift=True):
            count = random.randint(1, 5)
            context = random.choice([t.chords, t.modes, t.scales])(count)
            steps.append(Step(note, join(context)))
    return Exercise("Anchor Note", "Anchor note & use over...", steps, "DEXTERITY")


@exercise("any_note_any_chord", "THEORY")
def any_note_any_chord(g, quantity, instrument):
    t = g.t
    steps = []
    for _ in range(quantity):
        chord_note = t.key_note()
        melody = []
        while len(melody) < 4:
            candidate = t.relative_note(chord_note)
            if candidate in melody or candidate == chord_note:
                continue
            melody.append(candidate)
        steps.append(Step(f"Chord: {chord_note}", f"Notes: {join(melody)}"))
    return Exercise("Any note any chord", "Which X chord can contain Y? (play them too)", steps, "THEORY")


@exercise("arpeggio", "DEXTERITY")
def arpeggio(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step(chord, f"Suggested position: {g.t.chord_position()}") for chord in g.t.chords(quantity)]
    return Exercise("Arpeggio", random.choice(g.config["arpeggios"]), steps, "DEXTERITY")


@exercise("arpeggio_approach", "DEXTERITY")
def arpeggio_approach(g, quantity, instrument):
    output = arpeggio(g, quantity, instrument)
    if output is None:
        return None
    output.title = f"Approach arpeggio from {random.choice(['BELOW', 'ABOVE', 'MIXED'])}"
    return output


@exercise("artificial_octave", "DEXTERITY")
def artificial_octave(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    output = g.random_from_pool(instrument, exclude=WRAPPER_IDS)
    if output is None:
        return None
    output = copy.deepcopy(output)
    output.title += " Artificial octave"
    output.description += " with artificial octaves"
    return output


@exercise("bass_accompany", "EDUCATION")
def bass_accompany(g, quantity, instrument):
    if not (is_instrument(instrument) and is_bass(instrument)):
        return None
    return url_list(g, "bass_accompany", "Bass accompany", "Play along")


@exercise("bass_fill_in", "PERFORMANCE")
def bass_fill_in(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    step = Step("Apply bass fill in", g.t.advice())
    return Exercise("Bass fill in", "Apply bass fill in", [step], "PERFORMANCE",
                    link="https://www.youtube.com/results?search_query=bass+fill")


@exercise("chord_connection", "DEXTERITY")
def chord_connection(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step(improv, join(g.t.chords(random.randint(2, 4)))) for improv in g.t.improvs(quantity)]
    return Exercise("Chord Connection", "Connect chords via", steps, "DEXTERITY")


@exercise("chords", "DEXTERITY")
def chords(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = []
    for _ in range(quantity):
        items = [f"(P{g.t.chord_position()}) {chord}" for chord in g.t.chords(random.randint(2, 4))]
        steps.append(Step("From positions", join(items)))
    subtitle = random.choice(["Play the following chords", "Play walking bass lines", "Play with common notes"])
    return Exercise("Chords", subtitle, steps, "DEXTERITY")


@exercise("close_dissonant_notes", "DEXTERITY")
def close_dissonant_notes(g, quantity, instrument):
    output = common_chord_notes(g, quantity, instrument)
    output.title = "Close dissonant notes"
    output.description = "Play among chords"
    return output


@exercise("common_chord_notes", "THEORY")
def common_chord_notes(g, quantity, instrument):
    steps = []
    for _ in range(quantity):
        pair = g.t.chords(2, different_roots=True)
        steps.append(Step(join(pair), "Play transition"))
    return Exercise("Common chord notes", "Find common notes of chords", steps, "THEORY")


@exercise("degree_memo", "THEORY")
def degree_memo(g, quantity, instrument):
    chords_ = g.t.chords(quantity)
    degrees_ = g.t.degrees(quantity, exclude_unison=True)
    steps = [Step(f"{c} deg {d}", "follow by playing") for c, d in zip(chords_, degrees_)]
    return Exercise("Degree memo", "Tell the following note", steps, "THEORY")


@exercise("disco", "RIGHT_HAND")
def disco(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step(join(g.t.notes(4, same_shift=True)), "", g.t.bpm()) for _ in range(quantity)]
    return Exercise("Disco", "Play using right hand disco pattern", steps, "RIGHT_HAND")


@exercise("finger_independence", "LEFT_HAND")
def finger_independence(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    steps = []
    for _ in range(quantity):
        order = random.sample([number for number, _ in FRET_FINGERS], 4)
        movable = set(random.sample([number for number, _ in FRET_FINGERS], random.randint(1, 3)))
        pattern = " ".join(f"({n})" if n in movable else str(n) for n in order)
        bpm = g.t.bpm()
        steps.append(Step(f"Fret {g.t.fret()}", pattern, bpm))
    return Exercise("Finger independence", "Play sequence, moving some fingers", steps, "LEFT_HAND")


@exercise("random_251", "DEXTERITY")
def random_251(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    tuning = instrument.get("tuning") or [f"#{n}" for n in range(instrument["strings"], 0, -1)]
    steps = []
    for _ in range(quantity):
        text = f"{g.t.note()} {random.choice(['Major', 'Minor'])} 2-5-1"
        if has_strings(instrument):
            text += f" on {random.choice(tuning)} string"
        steps.append(Step(text, "", g.t.bpm()))
    return Exercise("Random 2-5-1", "Play a 2-5-1 pattern of your choice", steps, "DEXTERITY")


SKIP_STRINGS = (1, 3)


def finger_grid(fingers, strings):
    """Tab-like grid: one row per string in the used range (1 on top), one column per note,
    the finger number on its string."""
    rows = []
    for string in range(min(strings), max(strings) + 1):
        cells = [str(finger) if on == string else "-" for finger, on in zip(fingers, strings)]
        rows.append(f"S{string} |-" + "-".join(cells) + "-|")
    return "\n".join(rows)


@exercise("string_skip_finger_independence", "DEXTERITY")
def string_skip_finger_independence(g, quantity, instrument):
    if not has_strings(instrument) or instrument["strings"] < SKIP_STRINGS[1]:
        return None
    steps = []
    for _ in range(quantity):
        fingers = random.sample([number for number, _ in FRET_FINGERS], 4)
        strings = [random.choice(SKIP_STRINGS) for _ in fingers]
        while len(set(strings)) < 2:  # at least one skip
            strings = [random.choice(SKIP_STRINGS) for _ in fingers]
        steps.append(Step(f"Fret {g.t.fret()}", finger_grid(fingers, strings), g.t.bpm(), block=True))
    return Exercise("String Skipping Finger Independence",
                    "Play the finger sequence, skipping a string where shown; move down the fretboard",
                    steps, "DEXTERITY")


@exercise("fingers_234", "DEXTERITY")
def fingers_234(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    output = g.random_from_pool(instrument, exclude=WRAPPER_IDS)
    if output is None:
        return None
    output = copy.deepcopy(output)
    output.title += " Fingers 234"
    output.description += " with fingers 2 3 4 only"
    return output


@exercise("guitar_accompany", "EDUCATION")
def guitar_accompany(g, quantity, instrument):
    if not (is_instrument(instrument) and instrument["type"] == "Guitar"):
        return None
    return url_list(g, "guitar_accompany", "Guitar accompany", "Play along")


@exercise("harmonic", "DEXTERITY")
def harmonic(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    steps = [Step(chord) for chord in g.t.chords(quantity)]
    return Exercise("Harmonics", "Play harmonics over", steps, "DEXTERITY")


@exercise("idea_on_chords", "DEXTERITY")
def idea_on_chords(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step("Random Idea", join(g.t.chords(random.randint(2, 5)))) for _ in range(quantity)]
    return Exercise("Idea on chord", "Play the same idea over chords", steps, "DEXTERITY")


@exercise("improv", "PERFORMANCE")
def improv(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = []
    pool = []
    for _ in range(quantity):
        if not pool:
            pool = list(g.config["improvs"])
        steps.append(Step(pool.pop(random.randint(0, len(pool) - 1)), g.t.advice()))
    return Exercise("Improv", "Practice the improv approaches", steps, "PERFORMANCE")


@exercise("interval", "DEXTERITY")
def interval(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = []
    for _ in range(quantity):
        direction = random.choice(["Up", "Down"])
        min_degree = 0 if direction == "Up" else 4
        while True:
            pair = g.t.degrees(2, limit_octave=True, min_degree=min_degree)
            if pair[0] != pair[1] and abs(pair[1] - pair[0]) != 1:
                break
        steps.append(Step(f"{g.t.mode()} {direction}", join(pair, ", ")))
    return Exercise("Interval practice", "Play shifting intervals", steps, "DEXTERITY")


@exercise("key_signature_quiz", "THEORY")
def key_signature_quiz(g, quantity, instrument):
    t = g.t

    def chord_and_oddity():
        signature = t.key_signature()
        chord_type = random.choice(["major", "minor"])
        chord = signature[chord_type] + ("m" if chord_type == "minor" else "")
        oddity = next((o for o in ("sharps", "flats") if signature[o]), "sharps/flats")
        return chord, oddity

    steps = []
    for _ in range(quantity):
        quiz_type = random.randint(0, 3)
        if quiz_type == 0:
            chord, oddity = chord_and_oddity()
            text = f"? {oddity} in {chord}"
        elif quiz_type == 1:
            text = f"? {random.choice(['major', 'minor'])} has {random.randint(0, 7)} {random.choice(['sharps', 'flats'])}"
        elif quiz_type == 2:
            while True:
                odds = t.key_signature()[random.choice(["sharps", "flats"])]
                if odds:
                    break
            text = f"? {random.choice(['major', 'minor'])} has {random.choice(odds)}"
        else:
            chord, oddity = chord_and_oddity()
            text = f"{oddity} in {chord}?"
        steps.append(Step(text))
    return Exercise("Key signature quiz", "Answer the following questions", steps, "THEORY",
                    link=g.config.get("key_signature_url"))


@exercise("lazy_fingers", "LEFT_HAND")
def lazy_fingers(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    string_count = instrument["strings"]
    steps = []
    for _ in range(quantity):
        fingers = [number for number, _ in random.sample(FRET_FINGERS, random.randint(2, 4))]
        strings = []
        for _ in fingers:
            while True:
                string = random.randint(1, string_count)
                if not strings or abs(string - strings[-1]) <= 2:
                    break
            strings.append(string)
        steps.append(Step(f"Fret {g.t.fret()}", finger_grid(fingers, strings), g.t.bpm(), block=True))
    return Exercise("Lazy fingers", "Work your lazy fingers", steps, "LEFT_HAND")


@exercise("left_permutation", "LEFT_HAND")
def left_permutation(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    numbers = [number for number, _ in FRET_FINGERS]
    steps = []
    for _ in range(quantity):
        count = random.randint(1, g.config["max_left_permutation"])
        allow_duplicates = random.randint(0, 1) == 0
        permutations = []
        while len(permutations) < count:
            if allow_duplicates:
                candidate = [random.choice(numbers) for _ in range(random.randint(1, 4))]
            else:
                candidate = random.sample(numbers, 4)
            if candidate not in permutations:
                permutations.append(candidate)
        decorator = random.choice(["V", "L", ""])
        texts = []
        for permutation in permutations:
            items = []
            for number in permutation:
                mark = ""
                if decorator == "V" and random.randint(0, 1) == 0:
                    mark = ">"
                elif decorator == "L" and random.randint(0, 1) == 0:
                    mark = "."
                items.append(f"{mark}{number}")
            texts.append(" ".join(items))
        steps.append(Step(f"Fret {g.t.fret()}", " | ".join(texts), g.t.bpm()))
    return Exercise("Fret finger permutations", "Wander strings with the following", steps, "LEFT_HAND")


@exercise("metronome", "TIMING")
def metronome(g, quantity, instrument):
    return g.metronome(quantity)


@exercise("metronome_quintuplet", "TIMING")
def metronome_quintuplet(g, quantity, instrument):
    output = g.metronome(quantity)
    chars = ["o"] * 5
    for position in random.sample(range(5), random.randint(1, 5)):
        chars[position] = "X"
    output.title = "Metronome Quintuplet"
    output.description += f" in {''.join(chars)}"
    return output


@exercise("metronome_riff", "TIMING")
def metronome_riff(g, quantity, instrument):
    output = g.metronome(quantity)
    output.title = "Metronome riff"
    output.description = "Play riff over metronome"
    return output


@exercise("metronome_style", "TIMING")
def metronome_style(g, quantity, instrument):
    output = g.metronome(quantity)
    output.title += " Style"
    output.description += f" on {g.t.style()}"
    return output


@exercise("metronome_xlet", "TIMING")
def metronome_xlet(g, quantity, instrument):
    output = g.metronome(quantity)
    output.title += " XLET"
    output.description += f" in {random.choice([2, 3, 4, 5, 6])}lets"
    return output


@exercise("mind_bending", "LEFT_HAND")
def mind_bending(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    steps = [Step(g.t.note(), "", g.t.bpm()) for _ in range(quantity)]
    return Exercise("Mind bending", "Walk down the fretboard on:", steps, "LEFT_HAND")


@exercise("modal_exchange", "THEORY")
def modal_exchange(g, quantity, instrument):
    steps = []
    for _ in range(quantity):
        count = random.randint(2, 4)
        sequence = []
        had_exchange = False
        for position in range(count):
            chord = str(random.randint(1, 7))
            if (position > 0 and random.randint(0, 1) == 1) or (position == count - 1 and not had_exchange):
                chord += "!"
                had_exchange = True
            sequence.append(chord)
        steps.append(Step(join(sequence)))
    root = g.t.note() + random.choice(g.config["modes"])["chord"]
    return Exercise("Modal exchange", f"Root: {root}, exchange: {random.randint(2, 7)}", steps, "THEORY")


@exercise("notes_on_fretboard", "DEXTERITY")
def notes_on_fretboard(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    where = "string" if instrument["strings"] > 0 else "octave"
    steps = [Step(join(g.t.notes(random.randint(1, 3), same_shift=True), ", ")) for _ in range(quantity)]
    return Exercise("Single note memorization", f"Find the given note(s) on each {where}", steps, "DEXTERITY")


@exercise("notes_on_strings", "DEXTERITY")
def notes_on_strings(g, quantity, instrument, min_note_count=None):
    if not is_instrument(instrument):
        return None
    if instrument["strings"] > 0:
        subtitle, count = "Find the given notes on subsequent strings", instrument["strings"]
    else:
        subtitle, count = "Find the given notes on subsequent octaves", instrument["octaves"]
    if min_note_count is not None and min_note_count > count:
        count = min_note_count
    steps = [Step(join(g.t.notes(count, same_shift=True), ", ")) for _ in range(quantity)]
    return Exercise("Note memorization", subtitle, steps, "DEXTERITY")


@exercise("one_liner", "EDUCATION")
def one_liner(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = []
    pool = []
    for _ in range(quantity):
        if not pool:
            pool = list(g.config["one_liners"])
        steps.append(Step(pool.pop(random.randint(0, len(pool) - 1)), g.t.advice()))
    return Exercise("One-Liner", "Go over the one-liners", steps, "EDUCATION")


@exercise("online_lesson", "EDUCATION")
def online_lesson(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    return url_list(g, "online_lessons", "Online lesson", "Take an online lesson")


@exercise("penta_fill", "DEXTERITY")
def penta_fill(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [
        Step(f"{g.t.note()} {random.choice(['maj', 'min'])}", f"Suggested position: {g.t.chord_position()}")
        for _ in range(quantity)
    ]
    return Exercise("Pentatonic Fill", "Run pentatonic fills", steps, "DEXTERITY")


@exercise("play_out_pentatonic", "DEXTERITY")
def play_out_pentatonic(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step(f"{g.t.note()} Pentatonic", g.t.chord()) for _ in range(quantity)]
    return Exercise("Play out pentatonic", "Play X pentatonic and target Y", steps, "DEXTERITY")


@exercise("random_note_into_chord", "DEXTERITY")
def random_note_into_chord(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step(f"{g.t.relative_note(chord)} -> {chord}", g.t.advice()) for chord in g.t.chords(quantity)]
    return Exercise("Note into chord", "Transit random note into chord", steps, "DEXTERITY")


@exercise("right_hand", "RIGHT_HAND")
def right_hand(g, quantity, instrument):
    technique = g.t.right_hand_technique()
    support = random.choice([
        "accents", "anchor_note", "arpeggio", "interval", "left_permutation", "notes_on_fretboard",
        "notes_on_strings", "scale_degree_sequence", "scale_dexterity", "scale_on_chord",
        "chord_connection", "chords",
    ])
    output = g.make(support, quantity, instrument)
    if output is None:
        return None
    output.title = technique
    output.description += f"\nwith {technique}"
    output.category = "RIGHT_HAND"
    for step in output.steps:
        if step.bpm is None:
            step.bpm = g.t.bpm()
    return output


@exercise("scale_avoid", "DEXTERITY")
def scale_avoid(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step(scale, "Play without avoid notes") for scale in g.t.scales(quantity)]
    return Exercise("Scale avoid", "Scale without avoid notes", steps, "DEXTERITY")


@exercise("scale_degree_sequence", "DEXTERITY")
def scale_degree_sequence(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = []
    for _ in range(quantity):
        sequence = g.t.degrees(7)[: random.randint(2, 7)]
        steps.append(Step(g.t.scale(), join(sequence, ", ")))
    return Exercise("Scale degree sequence", "Play the sequence", steps, "DEXTERITY")


@exercise("scale_dexterity", "DEXTERITY")
def scale_dexterity(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = []
    for scale in g.t.scales(quantity):
        if random.randint(0, 1) == 0:
            secondary = f"Suggested position: {g.t.position()}"
        else:
            secondary = "Play at least 2 octaves"
        steps.append(Step(scale, secondary))
    options = ["Play a simple scale", "Play at least 2 octaves"]
    if instrument["strings"] > 0:
        options.append("Play scale - all strings / positions / fingers")
    return Exercise("Scale dexterity", random.choice(options), steps, "DEXTERITY")


@exercise("scale_on_chord", "DEXTERITY")
def scale_on_chord(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step(chord, f"Suggested position: {g.t.position()}") for chord in g.t.chords(quantity)]
    subtitle = f"{random.choice(['Play in', 'Play out'])} a scale on top of chord"
    return Exercise("Scale on chord", subtitle, steps, "DEXTERITY")


@exercise("slide", "LEFT_HAND")
def slide(g, quantity, instrument):
    if instrument["strings"] < 6:
        return None
    output = notes_on_fretboard(g, quantity, instrument)
    output.title = "Slide guitar"
    output.description = "Play the note(s) on each string with slide"
    output.category = "LEFT_HAND"
    return output


@exercise("small_window", "DEXTERITY")
def small_window(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = [Step("Melody", join(g.t.chords(random.randint(2, 5)))) for _ in range(quantity)]
    return Exercise("Small window", "Play in a small window", steps, "DEXTERITY")


@exercise("spaced_16", "TIMING")
def spaced_16(g, quantity, instrument):
    steps = []
    for _ in range(quantity):
        pattern = ["X"] * 4
        for position in random.sample(range(4), random.randint(1, 2)):
            pattern[position] = "o"
        steps.append(Step("".join(pattern), "", g.t.bpm()))
    return Exercise("Spaced 16th pattern", "Play the following pattern", steps, "TIMING")


@exercise("speed_up", "SPEED")
def speed_up(g, quantity, instrument):
    if not has_strings(instrument):
        return None
    core = random.choice([
        "arpeggio", "chord_connection", "idea_on_chords", "interval",
        "left_permutation", "scale_dexterity", "scale_on_chord",
    ])
    output = g.make(core, quantity, instrument)
    if output is None:
        return None
    output.title = "Speed Up"
    output.description += "\nSpeed up with metronome"
    output.category = "SPEED"
    for step in output.steps:
        step.bpm = g.t.bpm()
    return output


@exercise("style_tutorial", "EDUCATION")
def style_tutorial(g, quantity, instrument):
    return Exercise("Style", "Tutorial on", [Step(g.t.style())], "EDUCATION")


@exercise("tetra_chord", "DEXTERITY")
def tetra_chord(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    tetras = [["1", "2", "3", "5"], ["1", "b3", "4", "5"], ["1", "b3", "4", "b5"], ["1", "b2", "3", "5"]]
    steps = []
    for _ in range(quantity):
        notes = join(g.t.notes(random.randint(1, 4)))
        tetra = random.choice(tetras)
        groups = [" ".join(random.sample(tetra, 4)) for _ in range(random.randint(1, 2))]
        steps.append(Step(notes, " | ".join(groups)))
    return Exercise("Tetra Chords", "Play 4 note groupings on chords", steps, "DEXTERITY")


@exercise("transcription", "EDUCATION")
def transcription(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    return url_list(g, "transcriptions", "Transcription", "Transcribe:")


@exercise("triad_pair_arp", "DEXTERITY")
def triad_pair_arp(g, quantity, instrument):
    if not is_instrument(instrument):
        return None
    steps = []
    for _ in range(quantity):
        pair = g.t.whole_step_pair()
        if random.randint(0, 1) == 1:
            pair = [note + "-" for note in pair]
        tones = g.t.chord_tones(random.randint(2, 4))
        steps.append(Step(join(pair), join(tones, " ")))
    return Exercise("Triad pair arpeggios", "Play arpeggios on triad pairs", steps, "DEXTERITY")


@exercise("voice", "DEXTERITY")
def voice(g, quantity, instrument):
    if instrument["kind"] != "voice":
        return None
    return Exercise("Voice Pitch", "Do voice pitch exercises", [Step("Pick phone", "Use app")], "DEXTERITY")


def url_list(g, section, title, subtitle):
    items = g.config.get(section, [])
    if not items:
        return None
    lesson = items[0]
    return Exercise(title, subtitle, [Step(lesson["name"], g.t.advice())], "EDUCATION", link=lesson["url"])


# --------------------------------------------------------------------------- workout

def pick_instrument(config, wanted=None):
    instruments = config["instruments"]
    if wanted:
        key = wanted.lower()
        matches = [i for i in instruments if i["type"].lower() == key]
        matches = matches or [i for i in instruments if i.get("family", "").lower() == key]
        matches = matches or [i for i in instruments if i["kind"].lower() == key]
        if not matches:
            names = ", ".join(i["type"] for i in instruments)
            sys.exit(f"Unknown instrument '{wanted}'. Known: {names} (or family: bass)")
        return random.choice(matches)
    for instrument in instruments:
        if instrument.get("select_only"):
            return instrument
    while True:
        roll = random.randint(1, 100)
        for instrument in instruments:
            if instrument["from"] <= roll <= instrument["to"]:
                return instrument


def build_workout(gen, instrument, count=None, include=(), exclude=()):
    selection = gen.selection
    only = normalize_id(selection.get("only_select", "") or "")
    if only:
        result = gen.make(only, gen.step_count(), instrument)
        return [result] if result else []

    exclude_ids = {normalize_id(e) for e in exclude}
    candidates = []
    for exercise_id in gen.pool_ids(exclude_ids):
        result = gen.make(exercise_id, gen.step_count(), instrument)
        if result is not None:
            candidates.append(result)

    # Category balance (factory/category_balance.py)
    groups = list(GROUP_ORDER)
    random.shuffle(groups)
    by_group = {group: [] for group in groups}
    for candidate in candidates:
        by_group[candidate.group].append(candidate)

    if count is None:
        count = random.randint(selection["min_practice_count"], selection["max_practice_count"])
    per_group = max(1, round(count / len(groups)))

    output = []
    for group in groups:
        pool = by_group[group]
        for _ in range(per_group):
            if not pool:
                break
            output.append(pool.pop(random.randint(0, len(pool) - 1)))
    output = output[:count]

    # must_select (config) and --include (request) are always added
    forced = [normalize_id(i) for i in selection.get("must_select", [])] + [normalize_id(i) for i in include]
    present = {e.exercise_id for e in output}
    for exercise_id in forced:
        if exercise_id in present or exercise_id not in REGISTRY:
            continue
        result = gen.make(exercise_id, gen.step_count(), instrument)
        if result is not None:
            output.insert(0, result)
            present.add(exercise_id)
    return output


# --------------------------------------------------------------------------- output

def describe_instrument(instrument):
    if instrument["kind"] == "voice":
        return f"{instrument['type']} (voice)"
    if instrument["strings"] > 0:
        family = instrument.get("family", "")
        family_text = f"{instrument['strings']}-string {family}".strip()
        return f"{instrument['type']} ({family_text})"
    return f"{instrument['type']} ({instrument['octaves']} octaves)"


def to_markdown(instrument, exercises, seed):
    lines = [f"# Workout: {describe_instrument(instrument)}", ""]
    noun = "exercise" if len(exercises) == 1 else "exercises"
    lines.append(f"{len(exercises)} {noun} · seed {seed}")
    for number, item in enumerate(exercises, start=1):
        description = item.description.replace("\n", " · ").strip()
        lines += ["", f"## {number}. {item.title.strip()}"]
        lines.append(f"*{description}* · {item.group.title()} / {item.category.replace('_', ' ').title()} · `{item.exercise_id}`")
        if item.link:
            lines.append(f"Link: {item.link}")
        for index, step in enumerate(item.steps, start=1):
            text = f"{index}. **{step.main}**" if step.main else f"{index}."
            block = step.block
            if step.sub and not block:
                text += f" — {step.sub}"
            if step.bpm is not None:
                text += f" — {step.bpm} BPM"
            lines.append(text)
            if block:  # multi-line sub (e.g. a tab grid): indented code block under the list item
                lines += ["", "   ```", *(f"   {row}" for row in step.sub.split("\n")), "   ```"]
    return "\n".join(lines)


def catalog(gen):
    disabled = gen.disabled_ids()
    lines = ["id | category | group | status"]
    for exercise_id in sorted(REGISTRY):
        entry = REGISTRY[exercise_id]
        status = "disabled (dont_select)" if exercise_id in disabled else "enabled"
        if entry["custom"]:
            status += ", custom"
        lines.append(f"{exercise_id} | {entry['category']} | {CATEGORY_GROUP.get(entry['category'], 'UNDEFINED')} | {status}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Generate a random practice workout.")
    parser.add_argument("--instrument", help="instrument type (e.g. StingRay, Guitar, Keys) or family (bass)")
    parser.add_argument("--count", type=int, help="number of exercises (default: config)")
    parser.add_argument("--include", nargs="*", default=[], help="exercise ids that must be included")
    parser.add_argument("--exclude", nargs="*", default=[], help="exercise ids to leave out")
    parser.add_argument("--one", nargs="?", const="", metavar="ID",
                        help="generate a single exercise (random, or of the given id)")
    parser.add_argument("--steps", type=int, help="step count for --one")
    parser.add_argument("--list", action="store_true", help="list the exercise catalog")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--seed", type=int, help="random seed, to reproduce a workout")
    parser.add_argument("--config", default=str(CONFIG_PATH), help="path to config.json")
    args = parser.parse_args()

    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    seed = args.seed if args.seed is not None else random.randrange(1, 10**6)
    random.seed(seed)
    gen = Generator(config)

    if args.list:
        print(catalog(gen))
        return

    instrument = pick_instrument(config, args.instrument)

    if args.one is not None:
        if args.one:
            exercise_id = normalize_id(args.one)
            if exercise_id not in REGISTRY:
                sys.exit(f"Unknown exercise id '{args.one}'. Use --list.")
            result = gen.make(exercise_id, args.steps or gen.step_count(), instrument)
            if result is None:
                sys.exit(f"'{exercise_id}' does not apply to {instrument['type']}.")
        else:
            excluded = set(WRAPPER_IDS) | {normalize_id(e) for e in args.exclude}
            result = gen.random_from_pool(instrument, exclude=excluded)
        exercises = [result] if result else []
    else:
        exercises = build_workout(gen, instrument, args.count, args.include, args.exclude)

    if args.json:
        print(json.dumps({
            "seed": seed,
            "instrument": instrument,
            "exercises": [e.as_dict() for e in exercises],
        }, indent=2, ensure_ascii=False))
    else:
        print(to_markdown(instrument, exercises, seed))


if __name__ == "__main__":
    main()
