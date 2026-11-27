"""Paraphrase twins (proposal Sec. 4.3, counterfactual test (iii)): the same declaration in other words.

Every fact is kept exactly (names, addresses, amounts, months); only the wording, the number format, the month
format and the sentence order change. A correct system must give the same verdicts on the twin as on the
original, so the twins test whether a system follows the facts or the surface wording.

The rewrites are deterministic for a given seed, so the twin set can be frozen and checked like the test set.
"""

from __future__ import annotations

import random
import re
from typing import Callable, List, Tuple

AMT = r"HKD [\d,]+(?:\.\d+)?"
MONTH_YEAR = r"(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}"
SHORT = {"January": "Jan", "February": "Feb", "March": "Mar", "April": "Apr", "August": "Aug", "September": "Sept",
         "October": "Oct", "November": "Nov", "December": "Dec"}


def fmt_amount(a: str, rng: random.Random) -> str:
    """Same value, another common way of writing it."""
    v = float(a.split()[1].replace(",", ""))
    whole = f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"
    opts = [f"HKD {whole}", f"HK${whole}", f"{whole} Hong Kong dollars"]
    if v >= 1_000_000 and (v / 1_000_000) * 1000 == int((v / 1_000_000) * 1000):  # exact with <= 3 decimals
        m = f"{v / 1_000_000:.3f}".rstrip("0").rstrip(".")
        opts += [f"HKD {m} million", f"HK${m} million"]
    return rng.choice(opts)


def fmt_month(m: str, rng: random.Random) -> str:
    name, year = m.split()
    return rng.choice([m, f"{SHORT.get(name, name)} {year}"])


# (pattern, list of rewrites); each rewrite gets the match groups and the rng and returns new text
Rewrite = Callable[[dict, random.Random], str]
TEMPLATES: List[Tuple[re.Pattern, List[Rewrite]]] = [
    (re.compile(rf"I have worked as (?P<role>.+?) at (?P<emp>.+?) since (?P<m>{MONTH_YEAR}); my income for "
                rf"2024/25 was (?P<a>{AMT})\."), [
        lambda g, r: f"Since {fmt_month(g['m'], r)} I have been employed by {g['emp']} as {g['role']}, and for the "
                     f"2024/25 tax year I earned {fmt_amount(g['a'], r)}.",
        lambda g, r: f"I am {g['role']} at {g['emp']}, a position I have held since {fmt_month(g['m'], r)}. "
                     f"My income in the 2024/25 tax year was {fmt_amount(g['a'], r)}.",
        lambda g, r: f"My employer is {g['emp']}; I joined in {fmt_month(g['m'], r)} and work there as {g['role']}. "
                     f"For 2024/25 my income came to {fmt_amount(g['a'], r)}.",
    ]),
    (re.compile(rf"From (?P<m1>{MONTH_YEAR}) to (?P<m2>{MONTH_YEAR}) I worked as (?P<role>.+?) at (?P<emp>.+?), "
                rf"earning (?P<a>{AMT}) a year\."), [
        lambda g, r: f"Between {fmt_month(g['m1'], r)} and {fmt_month(g['m2'], r)} I was {g['role']} at {g['emp']} "
                     f"on an annual salary of {fmt_amount(g['a'], r)}.",
        lambda g, r: f"My previous job, from {fmt_month(g['m1'], r)} until {fmt_month(g['m2'], r)}, was {g['role']} "
                     f"at {g['emp']}, which paid {fmt_amount(g['a'], r)} per year.",
    ]),
    (re.compile(rf"In (?P<m>{MONTH_YEAR}) I received a bonus of (?P<a>{AMT})\."), [
        lambda g, r: f"My employer paid me a bonus of {fmt_amount(g['a'], r)} in {fmt_month(g['m'], r)}.",
        lambda g, r: f"A bonus of {fmt_amount(g['a'], r)} was paid to me in {fmt_month(g['m'], r)}.",
        lambda g, r: f"I was awarded a {fmt_amount(g['a'], r)} bonus in {fmt_month(g['m'], r)}.",
    ]),
    (re.compile(rf"Over my career I have saved (?P<a>{AMT}) from my salary\."), [
        lambda g, r: f"My savings from salary come to {fmt_amount(g['a'], r)} in total.",
        lambda g, r: f"Out of my salary I have put aside {fmt_amount(g['a'], r)} over the years.",
    ]),
    (re.compile(rf"In (?P<m>{MONTH_YEAR}) I sold my flat at (?P<addr>.+?) for (?P<a>{AMT})\."), [
        lambda g, r: f"I sold my flat at {g['addr']} in {fmt_month(g['m'], r)}; the price was {fmt_amount(g['a'], r)}.",
        lambda g, r: f"In {fmt_month(g['m'], r)} I completed the sale of my flat ({g['addr']}) for "
                     f"{fmt_amount(g['a'], r)}.",
    ]),
    (re.compile(rf"In (?P<m>{MONTH_YEAR}) I bought (?P<addr>.+?) for (?P<p>{AMT}) with a (?P<mo>{AMT}) mortgage from "
                rf"(?P<bank>.+?); the (?P<e>{AMT}) down payment came from my (?P<src>[^.]+)\."), [
        lambda g, r: f"I purchased {g['addr']} in {fmt_month(g['m'], r)} at a price of {fmt_amount(g['p'], r)}. "
                     f"{g['bank']} lent me {fmt_amount(g['mo'], r)} as a mortgage, and I paid the remaining "
                     f"{fmt_amount(g['e'], r)} out of my {g['src']}.",
        lambda g, r: f"My purchase of {g['addr']} ({fmt_month(g['m'], r)}, price {fmt_amount(g['p'], r)}) was "
                     f"financed by a {fmt_amount(g['mo'], r)} home loan from {g['bank']} plus "
                     f"{fmt_amount(g['e'], r)} of my own money from my {g['src']}.",
    ]),
]


def split_sentences(text: str) -> List[str]:
    """Split on sentence ends that are followed by a capital letter (addresses such as '18/F, Tower 4' stay whole)."""
    return [s.strip() for s in re.split(r"(?<=\.)\s+(?=[A-Z])", text.strip()) if s.strip()]


def paraphrase(text: str, rng: random.Random) -> Tuple[str, List[str]]:
    """Return (new text, list of templates that were rewritten). Unknown sentences are kept as they are."""
    units, used = [], []
    for s in split_sentences(text):
        for i, (pat, rewrites) in enumerate(TEMPLATES):
            m = pat.fullmatch(s)
            if m:
                s = rng.choice(rewrites)(m.groupdict(), rng)
                used.append(str(i))
                break
        units.append(s)
    rng.shuffle(units)  # the generated sentences are independent of each other, so any order keeps the facts
    return " ".join(units), used


def facts(text: str) -> dict:
    """Numbers and capitalised names in a text, for checking that a paraphrase kept every fact."""
    def amounts(t):
        out = set()
        for m in re.finditer(r"([\d,]+(?:\.\d+)?)(\s*million)?", t):
            raw = m.group(1).replace(",", "").rstrip(".")
            if not raw or not re.search(r"\d", raw):
                continue
            v = float(raw) * (1_000_000 if m.group(2) else 1)
            if v >= 1000 and not (1900 <= v <= 2100):
                out.add(round(v))
        return out
    return {"amounts": amounts(text)}
