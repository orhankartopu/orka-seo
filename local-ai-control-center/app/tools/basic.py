"""Temel araclar: hesap makinesi, tarih/saat, metin analizi."""

from __future__ import annotations

import ast
import datetime as _dt
import operator

from .base import Tool

_ALLOWED_BINOPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.FloorDiv: operator.floordiv,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_MAX_EXPR = 200        # karakter
_MAX_BITS = 10_000     # sonuc buyuklugu siniri (9**9**9 gibi ifadeler servisi kilitlemesin)


def _safe_eval(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        left, right = _safe_eval(node.left), _safe_eval(node.right)
        if isinstance(left, int) and isinstance(right, int):
            if isinstance(node.op, ast.Pow) and abs(left) > 1 and left.bit_length() * abs(right) > _MAX_BITS:
                raise ValueError("Sonuc cok buyuk.")
            if isinstance(node.op, ast.Mult) and left.bit_length() + right.bit_length() > _MAX_BITS:
                raise ValueError("Sonuc cok buyuk.")
        return _ALLOWED_BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_safe_eval(node.operand))
    raise ValueError("Desteklenmeyen islem.")


def _calculator(expr: str) -> str:
    expr = expr.strip()
    if not expr:
        raise ValueError("Bos ifade.")
    if len(expr) > _MAX_EXPR:
        raise ValueError("Ifade cok uzun.")
    return str(_safe_eval(ast.parse(expr, mode="eval")))


def _current_time(_: str) -> str:
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _text_stats(text: str) -> str:
    text = text.strip()
    words = len(text.split()) if text else 0
    return f"kelime={words}, karakter={len(text)}, satir={text.count(chr(10)) + 1 if text else 0}"


TOOLS = [
    Tool("calculator", "Aritmetik ifadeyi hesaplar.", "temel", _calculator, "12 * (3 + 4)", level="read"),
    Tool("current_time", "Simdiki tarih ve saati doner.", "temel", _current_time, "girdi gerekmez", level="read"),
    Tool("text_stats", "Metnin kelime/karakter/satir sayisini verir.", "temel", _text_stats, "metnin kendisi", level="read"),
]
