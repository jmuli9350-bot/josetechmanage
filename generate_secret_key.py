#!/usr/bin/env python
"""
Generate a new SECRET_KEY for Django production.
Run this script and copy the output to your .env or Vercel environment variables.
"""

from django.core.management.utils import get_random_secret_key

if __name__ == '__main__':
    secret_key = get_random_secret_key()
    print(f"SECRET_KEY={secret_key}")
