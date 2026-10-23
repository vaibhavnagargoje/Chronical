import sys


def tolerate_console_encoding():
    """Windows consoles (cp1252) cannot print every character in the content; replace instead of crashing."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='replace')
