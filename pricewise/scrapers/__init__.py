"""Genuine HTML scraping, separate from optional external API consumption."""
from .books import scrape_books
from .webscraper import scrape_electronics

__all__ = ["scrape_books", "scrape_electronics"]
