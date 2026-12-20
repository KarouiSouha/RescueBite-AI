import time

class AppError(Exception):
    """Erreur métier renvoyée proprement au client (message + code HTTP)."""
    def __init__(self, message, status=400):
        super().__init__(message); self.message, self.status = message, status

def now() -> int:
    return int(time.time())

def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))
