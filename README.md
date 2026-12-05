# pqgrind

Bot for Puzzle Quest: Immortal Edition (Steam) mini-games: forging (Master Craftsman, 21 anvils) and spell research.

## Setup (Windows 11)
```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

## Usage
```
# offline: read a screenshot and rank moves
.venv\Scripts\python -m pqgrind analyze screenshots\forge-mode.jpg --mode forge
.venv\Scripts\python -m pqgrind analyze screenshots\research-spell-mode.jpg --mode research --targets G=260,R=159,Y=82,B=349,L=28

# live, dry run (prints moves, no clicks)
.venv\Scripts\python -m pqgrind run --mode forge
# live with clicks
.venv\Scripts\python -m pqgrind run --mode forge --click

# stats
.venv\Scripts\python -m pqgrind report
```
Abort: Ctrl+C, or slam the mouse into a screen corner (pyautogui failsafe).
`--targets` are the points still needed (target minus current) per category: G R Y B mana, L scrolls.

## Recognition
Gems are matched against `pqgrind/data/prototypes.json`, built from labelled screenshots in
`screenshots/labels.json`. If cells show up as `?` at your resolution, add a screenshot plus its
8 label rows to `labels.json` and run `python -m pqgrind calibrate`.
Codes: B G R Y mana, P star, C coin, S skull, X +5 skull, A anvil, H hammer, L scroll.

## Tests
```
python -m unittest discover -s tests -t .
```
