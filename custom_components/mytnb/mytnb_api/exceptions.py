"""Exceptions raised by mytnb-api."""

from __future__ import annotations


class MyTNBError(Exception):
    """Base exception for myTNB API failures."""


class MyTNBAuthenticationError(MyTNBError):
    """Raised when authentication fails."""


class MyTNBResponseError(MyTNBError):
    """Raised when the API returns an unexpected or failed response."""
