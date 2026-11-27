<table border="0">
  <tr>
    <td>
      <!-- VERSION -->v1.00.00<br>
      <!-- DATE -->14-Sep-2026<br>
      macOS &nbsp;|&nbsp; Windows &nbsp;|&nbsp; Linux<br>
      <a href="https://landenlabs.com">Home</a>
    </td>
    <td>
      <a href="https://landenlabs.com">
        <img src="screens/landenlabs_400.webp" width="300" alt="LanDen Labs">
      </a>
    </td>
  </tr>
</table>

<img src="icon.png" width="72" align="left" alt="Paper Tape Calculator icon">

# Paper Tape Calculator

A Qt paper-tape calculator: type expressions on the tape and every `=` prints its
answer right after it, like a classic adding machine. Supports infix and RPN entry.

**By [LanDen Labs](https://github.com/landenlabs) (2026)**

---

## Screenshots

<table border="0">
  <tr>
    <td align="center">
      <img src="screens/start.png" width="360" alt="Empty tape on startup"><br>
      <em>Startup: empty tape with entry hints</em>
    </td>
    <td align="center">
      <img src="screens/example-1.png" width="360" alt="Infix calculations and running totals"><br>
      <em>Infix entries, running totals, and an error</em>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="screens/example-sum.png" width="360" alt="Using sum on a column and inline"><br>
      <em><code>sum</code> on a column, then <code>+ sum(1 2 3 4 5)=</code></em>
    </td>
    <td align="center">
      <img src="screens/help.png" width="360" alt="Help dialog"><br>
      <em>Help (F1): operators, functions, running totals, RPN</em>
    </td>
  </tr>
</table>

---

## Usage

```bash
pip install -r requirements.txt
python calc.py
```

Type on the tape. Each time you type **=**, everything entered since the previous
answer is computed and the answer is printed right after the `=`:

```
10+20= 30          10
+10= 40            +20
*2= 80             = 30
```

- An entry that **starts with an operator** (`+10=`) continues from the previous answer;
  an entry that starts with a number starts a new calculation.
- Numbers on separate lines with no operator between them are added (adding-machine column).
- Operators: `+ - * / % ^` (also `x × ÷ **`), parentheses, `#` comments, functions
  (`sqrt abs sin cos tan ln log exp round ...`), constants `pi e`, and `ans` for the previous answer.
- **`sum`** totals a list of values separated by spaces or newlines, written either
  `sum(10 20 30 40)=` or `10 20 30 sum=` (either form may span several lines).
  `sum( )` can be used inside larger expressions (`sum(10 20 30)/3=`); a trailing
  `sum` totals the whole entry (in RPN, the whole stack).
- Each evaluated entry is shaded in alternating colors; answers are bold, errors red.
  Long lines wrap, but an answer is always kept whole.
- **RPN** checkbox: values first, then the operator — `10 20+ =` or `10`, `20`, `+=`.
- **Undo** (Ctrl+Z) removes an `=` together with its answer. **Recalc** (Ctrl+R)
  re-computes the whole tape after you edit earlier entries.
- **Help** (F1) lists all operators. **Ctrl+Enter** appends `=`. **Clear Tape** (Ctrl+L) starts fresh.

---

## Project structure

```
py-calc/
├── calc.py                     # Main script (single-file GUI)
├── VERSION                     # Bare X.Y.Z, mirrors the VERSION literal in calc.py
├── set-version.bash            # Bump version, commit, tag, push (macOS/Linux)
├── set-version.ps1             # Bump version, commit, tag, push (Windows)
├── icon.png                    # App icon: title bar, Dock/taskbar, About dialog, README
├── icon.icns                   # App icon baked into the macOS release build
├── icon.ico                    # App icon baked into the Windows release build
├── make-icons.py               # Regenerate icon.icns/icon.ico from icon.png
├── requirements.txt
├── README.md
├── LICENSE
├── screens/                    # Images used in this README
└── .github/workflows/build.yml # Tag-triggered build + GitHub Release
```

---

## Releasing

Versions are bumped with `set-version.bash` (or `set-version.ps1` on Windows), run from
the repo root:

```bash
./set-version.bash -version 1.0.1 -message "Add subtraction support"
```

This updates `VERSION`, the `VERSION` literal hardcoded in `calc.py`, and the
version/date markers at the top of this README that feed the release build above.
The in-app "Built" date (About dialog) is derived from `calc.py`'s own file
timestamp, so it tracks the last version bump.

---

## License

Apache 2.0 © [LanDen Labs](https://github.com/landenlabs) 2026
