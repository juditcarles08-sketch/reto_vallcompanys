from datetime import datetime
from zoneinfo import ZoneInfo


SPAIN_TIME_ZONE = ZoneInfo("Europe/Madrid")


def spain_now():
    return datetime.now(SPAIN_TIME_ZONE)
