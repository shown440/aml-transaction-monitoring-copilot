"""Sanctions and watchlist name screening.

A list is **evidence, not configuration**: an alert names the list and
the version of it that produced the match, and both have to still be
readable when an examiner asks years later. Everything in this package
follows from that — versions are immutable, activation needs a second
signature, and nothing is ever edited in place.

The matcher in :mod:`src.watchlist.matching` is pure: no database, no
clock, no randomness, and every score computed in ``Decimal`` so the
evidence hash is identical on every machine.
"""
