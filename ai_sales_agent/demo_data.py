"""Clearly-labelled demo data (fictional companies) for the UI and CLI."""
from __future__ import annotations

from .models import Lead

DEMO_LEADS: list[dict] = [
    {"name": "Priya Sharma", "email": "priya@paynest.example", "company": "PayNest (demo)",
     "title": "VP of Sales", "industry": "fintech", "company_size": 240,
     "country": "India", "technologies": ["salesforce"], "funding_usd": 8_000_000,
     "page_views": 9, "email_opens": 4, "email_clicks": 2, "replies": 1},
    {"name": "Marcus Lee", "email": "marcus@cloudcart.example", "company": "CloudCart (demo)",
     "title": "Head of Growth", "industry": "ecommerce", "company_size": 85,
     "country": "Singapore", "page_views": 5, "email_opens": 2, "email_clicks": 1},
    {"name": "Sofia Rossi", "email": "sofia@chainledger.example",
     "company": "ChainLedger (demo)", "title": "Founder", "industry": "blockchain",
     "company_size": 32, "country": "UAE", "funding_usd": 2_500_000,
     "page_views": 7, "email_opens": 3, "email_clicks": 2, "replies": 1},
    {"name": "Tom Becker", "email": "tom@oldmill.example", "company": "OldMill (demo)",
     "title": "Office Assistant", "industry": "manufacturing", "company_size": 9000,
     "country": "Germany"},
]

DEMO_REPLIES = [
    "Sounds good, let's book a demo next week.",
    "No budget this quarter, try us next quarter.",
    "Please unsubscribe me.",
]


def demo_leads() -> list[Lead]:
    return [Lead.from_dict(dict(item)) for item in DEMO_LEADS]
