# pqgrind

Bot for Puzzle Quest: Immortal Edition (Steam) mini-games: forging (Master Craftsman, 21 anvils) and spell research.

## Setup (Windows 11)
```
python -m venv .venv
pip install -r requirements.txt
```

## Usage
```
# offline: read a screenshot and rank moves
python -m pqgrind analyze screenshots\forge-mode.jpg --mode forge
python -m pqgrind analyze screenshots\research-spell-mode.jpg --mode research --targets G=260,R=159,Y=82,B=349,L=28

# live, dry run (prints moves, no clicks)
python -m pqgrind run --mode forge
# live with clicks
python -m pqgrind run --mode forge --click

# stats
python -m pqgrind report
```
Abort: Ctrl+C, or slam the mouse into a screen corner (pyautogui failsafe).
Progress is read from the on-screen counters (forge `X / 21`, research targets). `--targets` overrides research targets
(points still needed per category: G R Y B mana, L scrolls) if the counters can't be read.

## Tests
```
python -m unittest discover -s tests -t .
```

## Third-party content
The screenshots in `screenshots/` and `pqgrind/data/win_emblem.png` contain artwork from
*Puzzle Quest: Immortal Edition*, © Infinity Plus Two and 505 Games. They are used here only to
test recognition and are not covered by this project's MIT license (see `LICENSE`).
