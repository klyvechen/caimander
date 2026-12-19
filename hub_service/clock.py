"""Time as UTC text (`YYYY-MM-DDTHH:MM:SSZ`, which sorts like time) and back."""
import calendar
import time


def iso(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


def seconds(text):
    return calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))
