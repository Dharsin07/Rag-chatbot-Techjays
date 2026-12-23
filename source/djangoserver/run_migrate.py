#!/usr/bin/env python
import os
import sys
import django

# Set up Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ragchatbot.settings')
sys.path.insert(0, os.path.dirname(__file__))

# Configure Django
django.setup()

# Run migrations
from django.core.management import call_command
try:
    call_command('migrate', 'ragchatbot', verbosity=2, interactive=True)
    print("\n✓ Migration completed successfully!")
except Exception as e:
    print(f"\n✗ Migration failed: {e}")
    sys.exit(1)
