---
name: kk-gtr
description: Generates a random instrument practice workout (bass, guitar, keys, voice) from Kerem's Guitar Training Remote exercise catalog. Use when the user asks for a workout, practice routine, practice session, daily exercises, or a random exercise for bass, guitar or keys, or invokes /kk-gtr.
---

# kk-gtr: random practice workouts

This skill ports Guitar Training Remote to a script. **All randomness comes from `scripts/gtr.py`.** Never invent exercises, chords, notes, fingerings or BPMs yourself, and never "fix" what the script produced (chord spellings like `Cb-9` or `Fb9sus4` are intentional, from the user's config).

## Generate a workout

Run from this skill's folder:

```bash
python3 scripts/gtr.py [options]
```

Map the user's request to options:

| User says | Option |
|---|---|
| nothing specific | *(none)*: random instrument, count from config |
| "bass" | `--instrument bass` (any bass: Jazz, Precision, StingRay, TMB) |
| a specific instrument: "StingRay", "P bass" → Precision, "J bass" → Jazz, "guitar", "keys", "vocal" | `--instrument <type>` |
| "6 exercises", "short workout" (≈5), "long workout" (≈14) | `--count N` |
| "make sure X is in it" | `--include <id>` |
| "no metronome stuff", "skip X" | `--exclude <id> ...` |
| "give me one exercise" / "one triad pair exercise" | `--one` / `--one <id>` |
| "same workout as before" | `--seed <seed shown in that workout>` |

Use `--list` to see exercise ids and categories (for example, "skip metronome stuff" = exclude every `metronome*` id plus `spaced_16`).

## Present it

- Show the script's markdown as it is: headings, steps, BPMs and links. You may tidy layout, but keep every value.
- `Link:` lines: render as a clickable link.
- Code blocks under a step (for example the string-skipping finger grid: rows are strings, top row is string 1, numbers are fingers) stay as code blocks so the columns line up.
- Steps with a BPM: the user sets their own metronome to that tempo. There is no app integration.
- Below the workout, add a one-line legend only for chord symbols that appear: `-` minor, `^` maj7, `0` half-diminished, `-^7` minor-major 7, `alt` altered, `aug` augmented, `(P1)/(P3)/(P5)` start the chord from its root/3rd/5th.
- Keep commentary short. Explain an exercise only when asked. The exercise texts are the user's own shorthand, so if you are unsure what one means, say so instead of guessing.

## Follow-ups

- **Swap exercise N**: run `--one --instrument <same type> --exclude <ids already in the workout>` and replace only that exercise.
- **Change one step or BPM**: rerun `--one <same id> --instrument <same type>` rather than editing values by hand.
- **"Add/remove an exercise permanently"**: the skill's files are read-only here. Explain the change needed (see `README.md`: a `custom_exercises` entry or a `dont_select` id in `config.json`) and give the exact JSON. The user applies it in their kk-gtr repo and re-uploads the skill.
