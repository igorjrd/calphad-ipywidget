"""Variables of a One Axis result and arithmetic expressions over them.

A variable is written the same way in Python and in the interface::

    T, TC                 temperature in K and in °C
    NP(phase), WP(phase)  mole and mass fraction of a phase
    X(el), W(el)          mole and mass fraction of an element in the alloy
    X(phase,el), W(phase,el)   the same inside a phase
    G, H, S, CP           Gibbs energy, enthalpy, entropy and heat capacity of the system
    G(phase), H(phase), S(phase), CP(phase)   the same for one phase
    MU(el), AC(el)        chemical potential and activity
    M                     molar mass of the alloy, g/mol

Energies are per mole of atoms; ``H/M`` gives J/g. Expressions combine variables with
``+ - * / **``, parentheses, numbers and ``ln log10 exp sqrt abs min max``. They are parsed
here and never executed as Python code.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from collections.abc import Sequence
from dataclasses import dataclass

MAX_LENGTH = 500

SYSTEM_PROPERTIES = ("G", "H", "S", "CP")
#: Description and unit of each variable name.
_NAMES = {
    "T": ("Temperature", "K"),
    "TC": ("Temperature", "°C"),
    "NP": ("Mole fraction of phase", ""),
    "WP": ("Mass fraction of phase", ""),
    "X": ("Mole fraction", ""),
    "W": ("Mass fraction", ""),
    "G": ("Gibbs energy", "J/mol"),
    "H": ("Enthalpy", "J/mol"),
    "S": ("Entropy", "J/(mol·K)"),
    "CP": ("Heat capacity", "J/(mol·K)"),
    "MU": ("Chemical potential", "J/mol"),
    "AC": ("Activity", ""),
    "M": ("Molar mass", "g/mol"),
}
#: Names usable without arguments and the numbers of arguments of those used with them.
_BARE = ("T", "TC", "G", "H", "S", "CP", "M")
_ARGUMENTS = {
    "NP": (1,),
    "WP": (1,),
    "X": (1, 2),
    "W": (1, 2),
    "G": (1,),
    "H": (1,),
    "S": (1,),
    "CP": (1,),
    "MU": (1,),
    "AC": (1,),
}

_CALL = re.compile(r"\b(NP|WP|X|W|G|H|S|CP|MU|AC)\s*\(([^()]*)\)", re.IGNORECASE)
_NAME = re.compile(r"\b(TC|T|G|H|S|CP|M)\b(?!\s*\()", re.IGNORECASE)

_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: math.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS = {
    "ln": math.log,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "sqrt": math.sqrt,
    "abs": abs,
    "min": min,
    "max": max,
}


class ExpressionError(ValueError):
    """An expression that cannot be read or does not apply to the result."""


@dataclass(frozen=True)
class Variable:
    name: str  # "NP", "H"...
    arguments: tuple[str, ...] = ()

    def __str__(self) -> str:
        return f"{self.name}({','.join(self.arguments)})" if self.arguments else self.name

    @property
    def unit(self) -> str:
        return _NAMES[self.name][1]

    @property
    def description(self) -> str:
        text = _NAMES[self.name][0]
        if not self.arguments:
            return text
        if self.name in ("X", "W"):
            *phase, element = self.arguments
            where = f" in {phase[0]}" if phase else ""
            return f"{text} of {element.title()}{where}"
        if self.name in ("MU", "AC"):
            return f"{text} of {self.arguments[0].title()}"
        if self.name in ("NP", "WP"):
            return f"{text} {self.arguments[0]}"
        return f"{text} of {self.arguments[0]}"


@dataclass(frozen=True)
class Expression:
    text: str  # normalized
    variables: tuple[Variable, ...]
    tree: ast.expr

    @property
    def variable(self) -> Variable | None:
        """The variable, when the expression is just one."""
        return self.variables[0] if isinstance(self.tree, ast.Name) else None

    @property
    def unit(self) -> str:
        return self.variable.unit if self.variable else ""

    @property
    def description(self) -> str:
        return self.variable.description if self.variable else self.text


def parse(text: str) -> Expression:
    text = str(text).strip()
    if not text:
        raise ExpressionError("Empty expression.")
    if len(text) > MAX_LENGTH:
        raise ExpressionError(f"Expression longer than {MAX_LENGTH} characters.")
    if "_" in _CALL.sub("", text):
        raise ExpressionError(f"Unknown name in {text!r}.")
    variables: list[Variable] = []

    def placeholder(variable: Variable) -> str:
        if variable not in variables:
            variables.append(variable)
        return f"_{variables.index(variable)}"

    def call(match: re.Match) -> str:
        name = match[1].upper()
        arguments = tuple(a.strip().upper() for a in match[2].split(","))
        if len(arguments) not in _ARGUMENTS[name] or not all(arguments):
            raise ExpressionError(f"Wrong arguments in {match[0]!r}.")
        return f" {placeholder(Variable(name, arguments))} "

    replaced = _CALL.sub(call, text)
    replaced = _NAME.sub(lambda m: placeholder(Variable(m[1].upper())), replaced)
    try:
        tree = ast.parse(replaced.strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError):
        raise ExpressionError(f"Could not read the expression {text!r}.") from None
    _check(tree, len(variables), text)
    if isinstance(tree, ast.Name):
        return Expression(str(variables[0]), tuple(variables), tree)
    return Expression(text, tuple(variables), tree)


def _check(node: ast.AST, count: int, text: str) -> None:
    """Accepts only arithmetic on numbers, variables and the listed functions."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return
    if isinstance(node, ast.Name) and node.id[1:].isdigit() and int(node.id[1:]) < count:
        return
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        children = [node.left, node.right]
    elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        children = [node.operand]
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and node.args
        and not node.keywords
    ):
        children = node.args
    else:
        raise ExpressionError(
            f"Not allowed in {text!r}. Use variables such as H or NP(FCC_A1), numbers, "
            f"+ - * / ** and {', '.join(_FUNCTIONS)}."
        )
    for child in children:
        _check(child, count, text)


def evaluate(expression: Expression, columns: Sequence[Sequence], length: int) -> tuple:
    """Value at each point, given one column per variable of the expression. ``None`` where a
    variable is absent or the operation is undefined (such as a division by zero)."""

    def value(node, row):
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            return row[int(node.id[1:])]
        if isinstance(node, ast.BinOp):
            return _BINARY[type(node.op)](value(node.left, row), value(node.right, row))
        if isinstance(node, ast.UnaryOp):
            return _UNARY[type(node.op)](value(node.operand, row))
        return _FUNCTIONS[node.func.id](*(value(a, row) for a in node.args))

    results = []
    for i in range(length):
        row = [column[i] for column in columns]
        result = None
        if all(item is not None for item in row):
            try:
                result = float(value(expression.tree, row))
            except (ArithmeticError, ValueError, TypeError):
                result = None
        results.append(result if result is not None and math.isfinite(result) else None)
    return tuple(results)
