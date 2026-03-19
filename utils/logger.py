"""
Simple terminal logger — color coded agent logs.
"""
from datetime import datetime

COLORS = {
    "green":  "\033[92m",
    "yellow": "\033[93m",
    "blue":   "\033[94m",
    "magenta":"\033[95m",
    "cyan":   "\033[96m",
    "red":    "\033[91m",
    "reset":  "\033[0m",
    "bold":   "\033[1m",
}

def _now():
    return datetime.now().strftime("%H:%M:%S")

def _log(agent: str, color: str, msg: str):
    c  = COLORS.get(color, "")
    r  = COLORS["reset"]
    b  = COLORS["bold"]
    print(f"{c}{b}[{_now()}] [{agent}]{r} {msg}", flush=True)

def intent_log(msg: str):   _log("INTENT  ", "cyan",    msg)
def router_log(msg: str):   _log("ROUTER  ", "yellow",  msg)
def booking_log(msg: str):  _log("BOOKING ", "blue",    msg)
def payment_log(msg: str):  _log("PAYMENT ", "magenta", msg)
def ticket_log(msg: str):   _log("TICKET  ", "green",   msg)
def notify_log(msg: str):   _log("NOTIFY  ", "green",   msg)
def error_log(msg: str):    _log("ERROR   ", "red",     msg)
def pax_log(msg: str):      _log("PAX     ", "cyan",    msg)