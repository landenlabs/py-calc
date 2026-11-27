#!/usr/bin/python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""Paper Tape Calculator - type expressions on a paper tape; every '='
computes everything entered since the previous answer and prints the
result right after the '=', like a classic adding-machine tape.

Supports infix (10+20=) and RPN (10 20 + =) entry. An entry that starts
with an operator (+10=) continues from the previous answer."""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QSize, QSettings, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImageReader,
    QKeySequence,
    QMovie,
    QPixmap,
    QShortcut,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
    QTextOption,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "Paper Tape Calculator"
VERSION = "v1.00.00"
WINDOW_TITLE = "%s - %s - LanDen Labs 2026" % (APP_NAME, VERSION)


# ======================================================================
# Expression evaluation (no Qt dependencies)
# ======================================================================

class CalcError(Exception):
    """A user-facing evaluation error (bad syntax, divide by zero, ...)."""


@dataclass
class Token:
    kind: str           # "num", "op", "lp", "rp", "ident"
    value: object       # float for num, str otherwise
    newline: bool       # a newline separated this token from the previous one


BINARY_OPS = ("+", "-", "*", "/", "%", "^")

# 1,234,567.89 (thousands separators) | 123.45 | .5  -- optional exponent.
_NUM_RE = re.compile(
    r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d*)?|\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
)
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")

# Multi-char / unicode operator spellings -> canonical operator.
_OP_ALIASES = {"**": "^", "×": "*", "·": "*", "÷": "/", "−": "-", "–": "-"}

CONSTANTS = {"pi": math.pi, "π": math.pi, "e": math.e, "tau": math.tau}


def _log(x: float) -> float:
    return math.log10(x)


FUNCTIONS = {
    "sqrt": math.sqrt,
    "abs": abs,
    "neg": lambda x: -x,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "ln": math.log,
    "log": _log,
    "log2": math.log2,
    "exp": math.exp,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
    "int": math.trunc,
}

# List functions take any number of values, separated by spaces or newlines:
#   sum(10 20 30)   - the list is inside the parentheses (works anywhere)
#   10 20 30 sum    - postfix: the list is the whole entry (infix) or the
#                     whole stack (RPN)
# math.fsum rounds once at the end, so long lists do not accumulate float error.
LIST_FUNCTIONS = {"sum": math.fsum}

# Words that mean "the previous answer".
PREV_WORDS = ("ans", "prev")


def tokenize(text: str, rpn: bool = False) -> list[Token]:
    """Split tape text into tokens. '#' starts a comment to end of line.
    In RPN mode a '-' glued to a following number (after whitespace or at
    the start) is a negative number, e.g. '10 -3 *'."""
    tokens: list[Token] = []
    i, n = 0, len(text)
    newline = False
    while i < n:
        c = text[i]
        if c == "#":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "\n":
            newline = True
            i += 1
            continue
        if c.isspace():
            i += 1
            continue

        two = text[i:i + 2]
        if two in _OP_ALIASES:
            tokens.append(Token("op", _OP_ALIASES[two], newline))
            i += 2
        elif c in _OP_ALIASES:
            tokens.append(Token("op", _OP_ALIASES[c], newline))
            i += 1
        elif (rpn and c == "-" and i + 1 < n and (text[i + 1].isdigit() or text[i + 1] == ".")
              and (i == 0 or text[i - 1].isspace() or text[i - 1] == "(")):
            m = _NUM_RE.match(text, i + 1)
            if not m:
                raise CalcError("bad number near '%s'" % text[i:i + 8])
            tokens.append(Token("num", -float(m.group().replace(",", "")), newline))
            i = m.end()
        elif c.isdigit() or c == ".":
            m = _NUM_RE.match(text, i)
            if not m:
                raise CalcError("bad number near '%s'" % text[i:i + 8])
            tokens.append(Token("num", float(m.group().replace(",", "")), newline))
            i = m.end()
        elif c in BINARY_OPS:
            tokens.append(Token("op", c, newline))
            i += 1
        elif c == "(":
            tokens.append(Token("lp", c, newline))
            i += 1
        elif c == ")":
            tokens.append(Token("rp", c, newline))
            i += 1
        elif c == "π":
            tokens.append(Token("ident", "pi", newline))
            i += 1
        elif c in "xX" and not (i + 1 < n and (text[i + 1].isalpha() or text[i + 1] == "_")):
            # A lone 'x' is multiply, even when glued to a number: 6x7.
            tokens.append(Token("op", "*", newline))
            i += 1
        else:
            m = _IDENT_RE.match(text, i)
            if not m:
                raise CalcError("unexpected character '%s'" % c)
            tokens.append(Token("ident", m.group().lower(), newline))
            i = m.end()
        newline = False
    return tokens


def _apply_binary(op: str, a: float, b: float) -> float:
    try:
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op == "/":
            return a / b
        if op == "%":
            return math.fmod(a, b) if b != 0 else a / b
        if op == "^":
            return math.pow(a, b)
    except ZeroDivisionError:
        raise CalcError("division by zero") from None
    except OverflowError:
        raise CalcError("number too large") from None
    except ValueError:
        raise CalcError("math domain error in %s %s %s" % (format_number(a), op, format_number(b))) from None
    raise CalcError("unknown operator '%s'" % op)


def _apply_func(name: str, x: float) -> float:
    try:
        return float(FUNCTIONS[name](x))
    except (ValueError, OverflowError):
        raise CalcError("%s(%s) is undefined" % (name, format_number(x))) from None


def _prev_value(prev: float | None) -> float:
    if prev is None:
        raise CalcError("no previous answer")
    return prev


class _InfixParser:
    """Recursive-descent parser. Precedence, lowest first:
         + -   (also implied '+' between values on separate lines)
         * / %
         unary - +, functions
         ^     (right associative, binds tighter than unary minus: -2^2 = -4)
    """

    def __init__(self, tokens: list[Token], prev: float | None):
        self.toks = tokens
        self.i = 0
        self.prev = prev

    def peek(self) -> Token | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self) -> Token:
        tok = self.peek()
        if tok is None:
            raise CalcError("expression ends too soon")
        self.i += 1
        return tok

    def parse(self) -> float:
        value = self.expr()
        tok = self.peek()
        if tok is not None:
            raise CalcError("unexpected '%s'" % _tok_text(tok))
        return value

    def expr(self) -> float:
        value = self.term()
        while True:
            tok = self.peek()
            if tok is None:
                return value
            if tok.kind == "op" and tok.value in ("+", "-"):
                self.i += 1
                value = _apply_binary(tok.value, value, self.term())
            elif tok.newline and tok.kind in ("num", "ident", "lp"):
                # Adding-machine column: values on separate lines are summed.
                value = _apply_binary("+", value, self.term())
            else:
                return value

    def term(self) -> float:
        value = self.unary()
        while True:
            tok = self.peek()
            if tok is not None and tok.kind == "op" and tok.value in ("*", "/", "%"):
                self.i += 1
                value = _apply_binary(tok.value, value, self.unary())
            else:
                return value

    def unary(self) -> float:
        tok = self.peek()
        if tok is not None and tok.kind == "op" and tok.value in ("-", "+"):
            self.i += 1
            v = self.unary()
            return -v if tok.value == "-" else v
        if tok is not None and tok.kind == "ident" and tok.value in FUNCTIONS:
            self.i += 1
            return self._power_tail(_apply_func(tok.value, self.unary()))
        return self.power()

    def power(self) -> float:
        return self._power_tail(self.primary())

    def _power_tail(self, base: float) -> float:
        tok = self.peek()
        if tok is not None and tok.kind == "op" and tok.value == "^":
            self.i += 1
            return _apply_binary("^", base, self.unary())
        return base

    def value_list(self, closing: bool) -> list[float]:
        """Parse values separated by spaces/newlines, up to ')' (closing=True,
        which is consumed) or the end of the entry. Each value may itself be
        an expression: sum(10 2*3 sqrt 16). Note '10 -3' reads as 10-3, which
        totals the same as the two values 10 and -3."""
        values: list[float] = []
        while True:
            tok = self.peek()
            if tok is None:
                if closing:
                    raise CalcError("missing ')'")
                return values
            if closing and tok.kind == "rp":
                self.i += 1
                return values
            start = self.i
            values.append(self.expr())
            if self.i == start:
                raise CalcError("unexpected '%s'" % _tok_text(tok))

    def primary(self) -> float:
        tok = self.take()
        if tok.kind == "num":
            return tok.value
        if tok.kind == "lp":
            value = self.expr()
            close = self.take()
            if close.kind != "rp":
                raise CalcError("missing ')'")
            return value
        if tok.kind == "ident":
            if tok.value in LIST_FUNCTIONS:
                nxt = self.peek()
                if nxt is None or nxt.kind != "lp":
                    raise CalcError("write %s(10 20 30) or put %s at the end: 10 20 30 %s"
                                    % (tok.value, tok.value, tok.value))
                self.i += 1
                values = self.value_list(closing=True)
                return _apply_list_func(tok.value, values)
            if tok.value in CONSTANTS:
                return CONSTANTS[tok.value]
            if tok.value in PREV_WORDS:
                return _prev_value(self.prev)
            raise CalcError("unknown word '%s'" % tok.value)
        raise CalcError("unexpected '%s'" % _tok_text(tok))


def _tok_text(tok: Token) -> str:
    return format_number(tok.value) if tok.kind == "num" else str(tok.value)


def _apply_list_func(name: str, values: list[float]) -> float:
    if not values:
        raise CalcError("%s has no values" % name)
    try:
        return float(LIST_FUNCTIONS[name](values))
    except OverflowError:
        raise CalcError("number too large") from None


def _eval_infix(tokens: list[Token], prev: float | None) -> float:
    # "+10" / "*2" etc. continue from the previous answer.
    if prev is not None and tokens[0].kind == "op":
        tokens = [Token("num", prev, False)] + tokens
    last = tokens[-1]
    if last.kind == "ident" and last.value in LIST_FUNCTIONS:
        # Postfix "10 20 30 sum": the list is everything before it in the entry.
        values = _InfixParser(tokens[:-1], prev).value_list(closing=False)
        return _apply_list_func(last.value, values)
    return _InfixParser(tokens, prev).parse()


def _eval_rpn(tokens: list[Token], prev: float | None) -> float:
    stack: list[float] = []
    prev_used = False

    def need(count: int, what: str):
        nonlocal prev_used
        # Too few operands: borrow the previous answer as the bottom value
        # once, so "10 +" adds 10 to the previous answer.
        if len(stack) < count and prev is not None and not prev_used and len(stack) == count - 1:
            stack.insert(0, prev)
            prev_used = True
        if len(stack) < count:
            raise CalcError("'%s' needs %d value%s" % (what, count, "s" if count > 1 else ""))

    # Stack depth at each open "sum(": ")" totals the values pushed since.
    groups: list[tuple[str, int]] = []

    def list_total(name: str, base: int):
        values = stack[base:]
        del stack[base:]
        stack.append(_apply_list_func(name, values))

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok.kind == "ident" and tok.value in LIST_FUNCTIONS:
            if i < len(tokens) and tokens[i].kind == "lp":
                groups.append((tok.value, len(stack)))
                i += 1
            else:
                # Postfix: total everything on the stack (inside the
                # innermost open "sum(" if there is one).
                list_total(tok.value, groups[-1][1] if groups else 0)
        elif tok.kind == "rp":
            if not groups:
                raise CalcError("')' without a matching 'sum('")
            name, base = groups.pop()
            list_total(name, base)
        elif tok.kind == "num":
            stack.append(tok.value)
        elif tok.kind == "op":
            need(2, tok.value)
            b = stack.pop()
            a = stack.pop()
            stack.append(_apply_binary(tok.value, a, b))
        elif tok.kind == "ident":
            if tok.value in CONSTANTS:
                stack.append(CONSTANTS[tok.value])
            elif tok.value in PREV_WORDS:
                stack.append(_prev_value(prev))
            elif tok.value in FUNCTIONS:
                need(1, tok.value)
                stack.append(_apply_func(tok.value, stack.pop()))
            else:
                raise CalcError("unknown word '%s'" % tok.value)
        else:
            raise CalcError("in RPN mode parentheses are only used with sum( )")
    if groups:
        raise CalcError("missing ')'")
    if len(stack) > 1:
        raise CalcError("%d values left on the stack - missing an operator?" % len(stack))
    return stack[0]


def evaluate(text: str, prev: float | None = None, rpn: bool = False) -> float:
    """Evaluate one tape entry. An empty entry repeats the previous answer."""
    tokens = tokenize(text, rpn)
    if not tokens:
        if prev is None:
            raise CalcError("nothing to compute")
        return prev
    value = _eval_rpn(tokens, prev) if rpn else _eval_infix(tokens, prev)
    if isinstance(value, complex) or not math.isfinite(value):
        raise CalcError("result is not a finite number")
    return float(value)


def format_number(value: float) -> str:
    """Format an answer as one word (no spaces) so tape wrapping keeps it whole."""
    if value == 0:
        return "0"
    if float(value).is_integer() and abs(value) < 1e15:
        return f"{int(value):,}"
    return f"{value:,.12g}"


# ======================================================================
# Help dialog
# ======================================================================

HELP_HTML = """
<h2>Paper Tape Calculator</h2>
<p>Type on the tape. Each time you type <b>=</b>, everything entered since the
previous answer is computed and the answer is printed right after the
<b>=</b>. Each computed entry is shaded a different color so you can see
what was just evaluated.</p>

<h3>Operators</h3>
<table cellspacing="0" cellpadding="3" border="1">
<tr><th align="left">Operator</th><th align="left">Meaning</th><th align="left">Example</th></tr>
<tr><td><code>+</code></td><td>add</td><td><code>10+20= 30</code></td></tr>
<tr><td><code>-</code> &nbsp; <code>&minus;</code></td><td>subtract / negate</td><td><code>50-8= 42</code></td></tr>
<tr><td><code>*</code> &nbsp; <code>x</code> &nbsp; <code>&times;</code></td><td>multiply</td><td><code>6x7= 42</code></td></tr>
<tr><td><code>/</code> &nbsp; <code>&divide;</code></td><td>divide</td><td><code>84/2= 42</code></td></tr>
<tr><td><code>%</code></td><td>remainder (modulo)</td><td><code>17%5= 2</code></td></tr>
<tr><td><code>^</code> &nbsp; <code>**</code></td><td>power (right-assoc.)</td><td><code>2^10= 1,024</code></td></tr>
<tr><td><code>( )</code></td><td>grouping (infix only)</td><td><code>(1+2)*3= 9</code></td></tr>
<tr><td><code>=</code></td><td>compute the pending entry</td><td></td></tr>
<tr><td><code>#</code></td><td>comment to end of line</td><td><code>12.50 # lunch</code></td></tr>
</table>
<p>Precedence (high to low): <code>^</code>, unary <code>-</code> and functions,
<code>* / %</code>, <code>+ -</code>.</p>

<h3>Functions &amp; constants</h3>
<p><code>sqrt abs neg sin cos tan asin acos atan ln log log2 exp
floor ceil round int</code> (trig uses radians), <code>sum</code> (see below)<br>
<code>pi e tau</code>, and <code>ans</code> (or <code>prev</code>) = previous answer.<br>
Infix: <code>sqrt(16)</code> or <code>sqrt 16</code> &nbsp; RPN: <code>16 sqrt</code></p>

<h3>Sum a list</h3>
<p><code>sum</code> totals any number of values separated by spaces or newlines.
Two ways to write it (both work in infix and RPN):</p>
<pre>sum(10 20 30 40)= 100      10 20 30 sum= 60
sum(                       10
10                         20
20                         30
)= 30                      sum= 60</pre>
<p><code>sum( )</code> marks the start and end of the list, so it also works inside
a larger expression: <code>sum(10 20 30)/3= 20</code>. A trailing <code>sum</code>
totals the whole entry (in RPN, the whole stack).</p>

<h3>Running totals</h3>
<p>An entry that <b>starts with an operator</b> continues from the previous answer:</p>
<pre>10
+20
= 30
+10
= 40
*2= 80</pre>
<p>Numbers on separate lines with no operator between them are added, like an
adding-machine column. An empty entry (<code>=</code> alone) repeats the previous answer.
Numbers may use thousands separators (<code>1,234.5</code>) and exponents (<code>1.5e6</code>).</p>

<h3>RPN mode</h3>
<p>With <b>RPN</b> checked, values come first and the operator follows:</p>
<pre>10 20+ = 30
10
20
+= 30
3 4 + 2 * = 14</pre>
<p>If an operator is missing a value, the previous answer is used, so
<code>10 + =</code> adds 10 to the previous answer. A <code>-</code> glued to a
number (<code>-5</code>) is a negative number.</p>

<h3>Keys &amp; buttons</h3>
<table cellspacing="0" cellpadding="2">
<tr><td><b>Ctrl+Enter</b></td><td>append <code>=</code> at the end of the tape</td></tr>
<tr><td><b>Recalc</b> (Ctrl+R)</td><td>re-compute the whole tape after editing earlier entries</td></tr>
<tr><td><b>Clear Tape</b> (Ctrl+L)</td><td>start a fresh tape</td></tr>
<tr><td><b>Help</b> (F1)</td><td>this page</td></tr>
<tr><td><b>Undo</b> (Ctrl+Z)</td><td>removes the last <code>=</code> together with its answer</td></tr>
</table>
"""


class HelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Help - " + APP_NAME)
        self.resize(560, 640)
        layout = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(HELP_HTML)
        layout.addWidget(browser)
        row = QHBoxLayout()
        row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        layout.addLayout(row)


# ======================================================================
# About dialog
# ======================================================================

def resource_path(name: str) -> Path:
    """Locate a bundled resource (e.g. icon.png), both when run from source
    and when frozen by PyInstaller, which unpacks --add-data into _MEIPASS."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base / name


def app_icon() -> QIcon:
    path = resource_path("icon.png")
    return QIcon(str(path)) if path.is_file() else QIcon()


def _build_date() -> str:
    """Release/build date, derived from this file's mtime -- set-version.bash
    rewrites the VERSION line on every release, so this tracks the last publish."""
    try:
        return datetime.fromtimestamp(Path(__file__).stat().st_mtime).strftime("%Y-%m-%d")
    except OSError:
        return "unknown"


def _bold_label(text: str) -> QLabel:
    lbl = QLabel(text)
    f = lbl.font()
    f.setBold(True)
    lbl.setFont(f)
    return lbl


_DIALOG_WIDTH = 420
_ANIM_MAX_W = _DIALOG_WIDTH - 32


def _animation_path() -> Path:
    return Path(__file__).parent / "screens" / "landenlabs_400.webp"


def _animation_display_size(path: Path) -> QSize:
    native = QImageReader(str(path)).size()
    if not native.isValid() or native.width() == 0:
        return QSize(_ANIM_MAX_W, _ANIM_MAX_W)
    scale = min(1.0, _ANIM_MAX_W / native.width())
    return QSize(int(native.width() * scale), int(native.height() * scale))


class AboutDialog(QDialog):
    """About box for the Paper Tape Calculator."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About " + APP_NAME)
        self.setModal(True)
        self.setFixedWidth(_DIALOG_WIDTH)

        self._movie: QMovie | None = None
        self._final_pixmap: QPixmap | None = None
        self._last_frame_num: int = -1

        root = QVBoxLayout(self)
        root.setSpacing(10)
        root.setContentsMargins(16, 16, 16, 16)

        self._anim_label = QLabel()
        self._anim_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        anim_path = _animation_path()
        if anim_path.exists():
            display_size = _animation_display_size(anim_path)
            self._anim_label.setFixedSize(display_size)
            self._movie = QMovie(str(anim_path))
            self._movie.setScaledSize(display_size)
            self._anim_label.setMovie(self._movie)
            self._movie.frameChanged.connect(self._on_frame_changed)
            root.addWidget(self._anim_label, alignment=Qt.AlignmentFlag.AlignCenter)

        header = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(app_icon().pixmap(48, 48))
        header.addWidget(icon_lbl)

        name_font = QFont()
        name_font.setPointSize(15)
        name_font.setBold(True)
        name_lbl = QLabel(APP_NAME)
        name_lbl.setFont(name_font)
        header.addWidget(name_lbl)
        header.addStretch(1)
        root.addLayout(header)

        desc = QLabel(
            f"{VERSION}  —  A paper-tape calculator: type expressions on the tape "
            "and each '=' prints its answer, like a classic adding machine."
        )
        desc.setWordWrap(True)
        root.addWidget(desc)

        root.addSpacing(4)

        form = QFormLayout()
        form.setSpacing(5)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.addRow(_bold_label("Author:"), QLabel("Dennis Lang"))
        form.addRow(_bold_label("Built:"), QLabel(_build_date()))
        form.addRow(QLabel(""), QLabel("Created by LanDen Labs (2026)"))

        link = QLabel('<a href="https://landenlabs.com">https://landenlabs.com</a>')
        link.setOpenExternalLinks(True)
        link.setTextFormat(Qt.TextFormat.RichText)
        form.addRow(_bold_label("Web:"), link)

        root.addLayout(form)
        root.addSpacing(6)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

    def showEvent(self, event):
        super().showEvent(event)
        if self._movie is not None:
            self._last_frame_num = -1
            self._final_pixmap = None
            self._movie.start()

    def _on_frame_changed(self, frame_num: int):
        if self._movie is None:
            return
        if frame_num == 0 and self._last_frame_num > 0:
            self._movie.stop()
            if self._final_pixmap is not None:
                self._anim_label.setMovie(None)
                self._anim_label.setPixmap(self._final_pixmap)
            return
        self._final_pixmap = self._movie.currentPixmap()
        self._last_frame_num = frame_num


# ======================================================================
# Tape widget + main window
# ======================================================================

# Evaluated text is tagged with custom char-format properties, so the tape's
# own text is the single source of truth: undo/redo, paste and edits never
# get out of sync with separate bookkeeping.
#   GROUP_PROP  - on every evaluated char: index of its evaluation (for shading)
#   RESULT_PROP - on inserted answer text: repr(value), or "" for an error
GROUP_PROP = QTextFormat.Property.UserProperty.value + 1
RESULT_PROP = QTextFormat.Property.UserProperty.value + 2

GROUP_COLORS = ("#1f5fbf", "#2e7d32")      # alternating: blue, green
GROUP_BACKGROUNDS = ("#eef3fc", "#eef7ee")
ERROR_COLOR = "#c62828"
PENDING_COLOR = "#202020"


def _group_format(group: int) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(GROUP_COLORS[group % 2]))
    fmt.setBackground(QColor(GROUP_BACKGROUNDS[group % 2]))
    fmt.setProperty(GROUP_PROP, group)
    return fmt


def _result_format(group: int, stored: str) -> QTextCharFormat:
    fmt = _group_format(group)
    fmt.setFontWeight(QFont.Weight.Bold)
    if not stored:
        fmt.setForeground(QColor(ERROR_COLOR))
    fmt.setProperty(RESULT_PROP, stored)
    return fmt


class TapeEdit(QPlainTextEdit):
    """Plain text edit where Ctrl+Return appends an '=' to the tape.

    Typing '=', pasting and drag-and-drop run the edit and the evaluation it
    triggers inside one edit block, so a single Undo removes the '=' and its
    answer together (otherwise Undo would leave a bare '=' that immediately
    re-evaluates)."""

    def __init__(self, on_equals, on_commit, parent=None):
        super().__init__(parent)
        self._on_equals = on_equals
        self._on_commit = on_commit

    def run_and_commit(self, edit):
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            edit()
            self._on_commit()
        finally:
            cur.endEditBlock()

    def keyPressEvent(self, event):
        mods = event.modifiers()
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            mods & Qt.KeyboardModifier.ControlModifier
        ):
            self._on_equals()
            return
        if event.text() == "=" and not mods & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier
        ):
            self.run_and_commit(lambda: super(TapeEdit, self).keyPressEvent(event))
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source):
        # Covers both paste and drop.
        self.run_and_commit(lambda: super(TapeEdit, self).insertFromMimeData(source))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(WINDOW_TITLE)
        self.setWindowIcon(app_icon())
        self.resize(420, 560)
        self._settings = QSettings("LanDen Labs", APP_NAME)
        self._busy = False
        self._process_queued = False
        self._last_error: str | None = None

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        self.tape = TapeEdit(self.append_equals, self._process_tape)
        tape_font = QFont("Menlo")
        tape_font.setStyleHint(QFont.StyleHint.Monospace)
        tape_font.setPointSize(13)
        self.tape.setFont(tape_font)
        # Wrap at spaces; only break inside a "word" if it can't fit a line.
        # Answers are inserted as " <number>" with no internal spaces, so an
        # answer always moves to the next line as a whole.
        self.tape.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.tape.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.tape.setStyleSheet(
            "QPlainTextEdit { background-color: #fdfdf5; color: %s; "
            "border: 1px solid #c8c8c0; padding: 8px; }" % PENDING_COLOR
        )
        self.tape.textChanged.connect(self._queue_process)
        self.tape.cursorPositionChanged.connect(self._sync_cursor_format)
        layout.addWidget(self.tape, stretch=1)

        self.status_label = QLabel()
        status_font = self.status_label.font()
        status_font.setPointSize(13)
        status_font.setBold(True)
        self.status_label.setFont(status_font)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        btn_row = QHBoxLayout()
        self.rpn_check = QCheckBox("RPN")
        self.rpn_check.setToolTip("Reverse Polish Notation: values first, then the operator (10 20 + =)")
        self.rpn_check.setChecked(self._settings.value("rpn", False, type=bool))
        self.rpn_check.toggled.connect(self._on_rpn_toggled)
        btn_row.addWidget(self.rpn_check)
        btn_row.addStretch(1)

        self.help_btn = QPushButton("Help")
        self.help_btn.setToolTip("Supported operators and usage (F1)")
        self.help_btn.clicked.connect(self.show_help)
        btn_row.addWidget(self.help_btn)

        self.recalc_btn = QPushButton("Recalc")
        self.recalc_btn.setToolTip("Re-compute every '=' on the tape (Ctrl+R)")
        self.recalc_btn.clicked.connect(self.recalc_tape)
        btn_row.addWidget(self.recalc_btn)

        self.clear_btn = QPushButton("Clear Tape")
        self.clear_btn.setToolTip("Start a fresh tape (Ctrl+L)")
        self.clear_btn.clicked.connect(self.clear_tape)
        btn_row.addWidget(self.clear_btn)

        self.about_btn = QPushButton("About")
        self.about_btn.clicked.connect(self.show_about)
        btn_row.addWidget(self.about_btn)

        layout.addLayout(btn_row)

        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.clear_tape)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.recalc_tape)
        QShortcut(QKeySequence("F1"), self, activated=self.show_help)

        self._update_placeholder()
        self._update_status()

    # ----- tape state -------------------------------------------------

    @property
    def rpn(self) -> bool:
        return self.rpn_check.isChecked()

    def _scan_tape(self) -> tuple[int, int, float | None]:
        """Walk the tape backwards. Returns (pending_start, next_group,
        prev_answer): where un-evaluated text begins, the shading index for
        the next evaluation, and the last answer (None if none or an error)."""
        doc = self.tape.document()
        pending_start = 0
        last_group: int | None = None
        block = doc.lastBlock()
        while block.isValid():
            frags = []
            it = block.begin()
            while not it.atEnd():
                frags.append(it.fragment())
                it += 1
            for frag in reversed(frags):
                fmt = frag.charFormat()
                if last_group is None and fmt.hasProperty(GROUP_PROP):
                    last_group = int(fmt.property(GROUP_PROP))
                    pending_start = frag.position() + frag.length()
                if fmt.hasProperty(RESULT_PROP):
                    stored = fmt.property(RESULT_PROP)
                    prev = float(stored) if stored else None
                    return pending_start, (last_group or 0) + 1, prev
            block = block.previous()
        return pending_start, 0 if last_group is None else last_group + 1, None

    def _text_range(self, start: int, end: int) -> str:
        cur = QTextCursor(self.tape.document())
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        return cur.selectedText().replace(" ", "\n").replace(" ", "\n")

    def _queue_process(self):
        # Evaluate on the next event-loop pass, not inside textChanged: the
        # keystroke/paste edit is still open then, and joining it from inside
        # leaves the undo stack unusable.
        if self._busy or self._process_queued:
            return
        self._process_queued = True
        QTimer.singleShot(0, self._process_tape)

    def _process_tape(self):
        """Evaluate every '=' in the pending (un-evaluated) part of the tape."""
        self._process_queued = False
        if self._busy:
            return
        self._busy = True
        try:
            doc = self.tape.document()
            while True:
                start, group, prev = self._scan_tape()
                found = doc.find("=", start)
                if found.isNull():
                    break
                self._evaluate_entry(start, found.selectionStart(), group, prev)
        finally:
            self._busy = False
        self._sync_cursor_format()
        self._update_status()

    def _evaluate_entry(self, start: int, eq_pos: int, group: int, prev: float | None):
        expr = self._text_range(start, eq_pos)
        try:
            value = evaluate(expr, prev, self.rpn)
            answer, stored = format_number(value), repr(value)
            self._last_error = None
        except CalcError as ex:
            answer, stored = "Error", ""
            self._last_error = str(ex)

        doc = self.tape.document()
        after = doc.characterAt(eq_pos + 1)
        # Leading space lets the answer wrap as one word; add a trailing space
        # if text was already glued right after the '=' (e.g. pasted "1+1=5").
        text = " " + answer + ("" if after in ("", " ", " ", "\t", "\0") else " ")

        cur = QTextCursor(doc)
        # When called from TapeEdit.run_and_commit this nests inside the edit
        # that typed the '=', so they undo as one step.
        cur.beginEditBlock()
        cur.setPosition(start)
        cur.setPosition(eq_pos + 1, QTextCursor.MoveMode.KeepAnchor)
        cur.setCharFormat(_group_format(group))
        cur.setPosition(eq_pos + 1)
        cur.insertText(text, _result_format(group, stored))
        cur.endEditBlock()

    def _sync_cursor_format(self):
        """Typing at the end of the tape must not inherit the shading of the
        answer just before it, or new text would look (and count as) evaluated."""
        if self._busy:
            return
        cur = self.tape.textCursor()
        if cur.hasSelection():
            return
        start, _, _ = self._scan_tape()
        if cur.position() >= start:
            self.tape.setCurrentCharFormat(QTextCharFormat())

    def _update_status(self):
        start, _, prev = self._scan_tape()
        mode = "RPN" if self.rpn else "Infix"
        if self._last_error:
            self.status_label.setStyleSheet("color: %s;" % ERROR_COLOR)
            self.status_label.setText("Error: %s   [%s]" % (self._last_error, mode))
            return
        self.status_label.setStyleSheet("")
        parts = []
        if prev is not None:
            parts.append("Answer: %s" % format_number(prev))
        pending = self._text_range(start, self.tape.document().characterCount() - 1)
        if pending.strip():
            try:
                parts.append("pending = %s" % format_number(evaluate(pending, prev, self.rpn)))
            except CalcError:
                pass
        if not parts:
            parts.append("Type an entry and '=' to compute")
        self.status_label.setText("   ".join(parts) + "   [%s]" % mode)

    def _update_placeholder(self):
        if self.rpn:
            self.tape.setPlaceholderText("RPN: values then operator, e.g.  10 20 + =\nPress Help for more.")
        else:
            self.tape.setPlaceholderText("Type an entry then '=', e.g.  10+20=\n+10=  adds to the answer.\nPress Help for more.")

    def _on_rpn_toggled(self, checked: bool):
        self._settings.setValue("rpn", checked)
        self._update_placeholder()
        self._last_error = None
        self._update_status()
        self.tape.setFocus()

    # ----- actions ----------------------------------------------------

    def append_equals(self):
        cur = self.tape.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        self.tape.setTextCursor(cur)
        self.tape.run_and_commit(lambda: self.tape.insertPlainText("="))
        self.tape.ensureCursorVisible()

    def recalc_tape(self):
        """Strip every answer and all shading, then re-evaluate from the top,
        so edits to earlier entries flow through. One Undo reverts it."""
        doc = self.tape.document()
        results: list[tuple[int, int]] = []
        block = doc.firstBlock()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.charFormat().hasProperty(RESULT_PROP):
                    results.append((frag.position(), frag.length()))
                it += 1
            block = block.next()

        cur = QTextCursor(doc)
        cur.beginEditBlock()
        try:
            for pos, length in reversed(results):
                cur.setPosition(pos)
                cur.setPosition(pos + length, QTextCursor.MoveMode.KeepAnchor)
                cur.removeSelectedText()
            cur.select(QTextCursor.SelectionType.Document)
            cur.setCharFormat(QTextCharFormat())
            self._last_error = None
            self._process_tape()
        finally:
            cur.endEditBlock()
        self.tape.setFocus()

    def clear_tape(self):
        self.tape.clear()
        self._last_error = None
        self.tape.setCurrentCharFormat(QTextCharFormat())
        self._update_status()

    def show_help(self):
        HelpDialog(self).exec()

    def show_about(self):
        AboutDialog(self).exec()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
