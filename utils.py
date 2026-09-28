"""Demo target file with two intentional bugs for agent.py to find and fix.

1. calculate_average([]) crashes with ZeroDivisionError
2. get_user_name(None) crashes with a TypeError
"""


def calculate_average(numbers):
    total = 0
    for num in numbers:
        total += num
    return total / len(numbers)


def get_user_name(user):
    return user["name"].upper()
