# kk-gtr

A Claude skill that generates random practice workouts. It ports [Guitar Training Remote](https://github.com/keremkoseoglu/Guitar-Training-Remote) to a script, without the GUI and the Mac app integrations.

```
kk-gtr/
├── SKILL.md          instructions Claude follows
├── config.json       your instruments, vocabulary, selection rules, custom exercises
├── scripts/gtr.py    the generator (Python 3, standard library only)
└── README.md         this file
```

Run it locally to try changes:

```bash
python3 scripts/gtr.py                       # full workout
python3 scripts/gtr.py --instrument bass     # any bass
python3 scripts/gtr.py --one small_window    # a single exercise
python3 scripts/gtr.py --list                # catalog with ids and status
```

## How a workout is built

The same logic as the app's `CategoryBalance` factory:

1. **Instrument:** `select_only: true` wins; otherwise roll 1–100 against each instrument's `from`/`to`. (Vocal is 106–110, so the roll never picks it; ask for it explicitly.)
2. **Candidates:** every enabled exercise that fits the instrument, each with 1 to `max_steps_per_exercise` steps.
3. **Balance:** candidates are grouped into Technique, Theory, Dexterity, Performance and Education. Each group gets `round(count / 6)` slots (6 includes the empty "Undefined" group). With a count of 12 that's 2 per group, so a workout usually has **10** exercises, just like the app.
4. `must_select` ids are always added; `only_select` returns just that exercise.

## Removing an exercise

Add its id to `practice_selection.dont_select` in `config.json`, for example `"scale_avoid"`. The old `practice.scale_avoid` form also works.

## Adding an exercise

### Simple: a template in config.json

Add an entry to `custom_exercises`. No Python needed:

```json
{
  "id": "guide_tones",
  "title": "Guide tones",
  "subtitle": "{choice:Ascending|Descending} 3rds and 7ths",
  "category": "THEORY",
  "requires": { "kind": "instrument", "min_strings": 4 },
  "steps": {
    "main": "{chords:3-4}",
    "sub": "Start on {choice:3|7}, fret {fret}",
    "bpm": true
  }
}
```

- **category:** `RIGHT_HAND`, `LEFT_HAND`, `SPEED` (Technique group), `THEORY`, `DEXTERITY`, `PERFORMANCE`, `TIMING` (Performance group), `EDUCATION`.
- **requires** (all optional): `kind` (`instrument` / `voice`), `min_strings`, `types` (list, for example `["Guitar"]`), `family` (`bass`).
- **steps.count:** omit for a random 1–`max_steps_per_exercise`, or give a number.
- **steps.bpm:** `true` adds a random BPM from `bpm_range` to each step.
- **link** (optional): a URL shown with the exercise.

Tokens for `title`, `subtitle`, `main` and `sub`:

| Token | Gives |
|---|---|
| `{note}` / `{notes:1-3}` | random note(s) |
| `{key}` | a major or minor key root |
| `{chord}` / `{chords:2-4}` | random chord(s) from `chord_types` |
| `{mode}` `{scale}` / `{modes:2}` | note + mode from `modes` |
| `{degree}` / `{degrees:2-7}` | scale degree(s) |
| `{chord_tones:2-4}` | distinct picks of 1 3 5 7 |
| `{position}` | 1–7 &nbsp;·&nbsp; `{chord_position}`: 1/3/5 &nbsp;·&nbsp; `{fret}`: 4–12 |
| `{bpm}` `{style}` `{advice}` `{improv}` `{technique}` | one item from the matching config list |
| `{pick:<config list>}` | any list in config.json, for example `{pick:one_liners}` |
| `{choice:a\|b\|c}` | one of the options |
| `{int:2-5}` | a number |

`-` ranges are random; a single number is fixed.

### Complex: a Python function

For logic that templates can't express, add a function to `scripts/gtr.py`, next to the others:

```python
@exercise("my_exercise", "DEXTERITY")
def my_exercise(g, quantity, instrument):
    if not is_instrument(instrument):
        return None                      # not applicable to this instrument
    steps = [Step(g.t.chord(), f"Suggested position: {g.t.position()}") for _ in range(quantity)]
    return Exercise("My exercise", "Subtitle", steps, "DEXTERITY")
```

`g.t` holds all the random pickers (see the `Theory` class). Or ask Claude Code to write it.

## Deploying

After a change, run `./build.sh` and upload `dist/kk-gtr.skill` on claude.ai under **Settings → Capabilities → Skills** (on the existing skill: upload a new version). A `.skill` file is a zip of the skill folder. New chats use the new version.

```bash
./build.sh        # creates dist/kk-gtr.skill
```

## Differences from the app

- No Mac apps: no FlukeBox, iReal Pro, Modus, MainStage, UAD Console or lesson files. *16th Ghost Note Motor*, *Transcribe rep.* and *Lesson notes* were removed because they depended entirely on those.
- Metronome steps show a BPM; set your own metronome.
- *Improv* shows a performance advice instead of an iReal song. *Metronome riff* has no FlukeBox playlist.
- Web-link exercises (*Online lesson*, *Transcription*, *Bass/Guitar accompany*, *Key signature quiz*) show the link. They always use the first item in their list, as in the app; there are no Remove/Requeue buttons, so reorder the list in `config.json`.
- No "different instrument than last time" rule, because nothing is stored between chats.
- Bass instruments have `"family": "bass"` in config.json. The app checked for `"Bass"` in the type name, which none of Jazz/Precision/StingRay/TMB contain, so *Bass accompany* could never appear.
- Fixed app bugs that silently dropped exercises: *Speed Up* and *Approach arpeggio* failed on one of their random choices; *Accents* and the right-hand exercises could never use their first or last support exercise; *Metronome Quintuplet* sometimes crashed; *Artificial octave* and *Fingers 234* could recurse into each other; *Common chord notes* could crash when the two roots matched.
