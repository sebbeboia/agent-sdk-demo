"""Små hjelpefunksjoner.

Tidligere krasjet:
1. calculate_average([]) med ZeroDivisionError
2. get_user_name(None) med TypeError
3. calculate_average(<generator>) med TypeError (len() på generator)
"""


def calculate_average(numbers):
    """Returner gjennomsnittet av ``numbers``, eller 0.0 hvis den er tom.

    Godtar enhver iterable (liste, tuppel, generator osv.) og ``None``.
    """
    if numbers is None:
        return 0.0
    values = list(numbers)
    if not values:
        return 0.0
    return sum(values) / len(values)


def get_user_name(user):
    """Returner brukerens navn i store bokstaver, eller None hvis det mangler."""
    if not isinstance(user, dict):
        return None
    name = user.get("name")
    if not isinstance(name, str):
        return None
    return name.upper()
