"""Withholding tax (Quellensteuer), subsequent ordinary assessment (NOV) and foreign-national handling (G13).

* ``routes``  - which route applies (one of six), with reason, deadline, what to do and the source claims.
* ``compare`` - voluntary NOV against staying on withholding, in estimated CHF.
* ``credit``  - the withheld tax is credited exactly once in the refund or payment estimate.
* ``suggestions`` - optimisation notes with trigger conditions, each backed by a claim.

Standard library only. Every figure and rule comes from a claim in the year pack's withholding claim file
or the rest of the year pack; a missing fact or claim gives "cannot quantify yet" or "needs an advisor".
"""
from .book import load_book
from .routes import ROUTES, RouteDecision, arrival_facts, decide_route, facts_from_answers

__all__ = ["ROUTES", "arrival_facts", "RouteDecision", "decide_route", "facts_from_answers", "load_book"]
