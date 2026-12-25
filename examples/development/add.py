#!/usr/bin/env python3
"""Add or subtract two signed integers and print the result.

Usage:
    add.py A B        prints A + B
    add.py --subtract A B  prints A - B

A and B are signed integers (an optional leading + or - is accepted).
"""

import sys


def main(argv: list[str]) -> int:
    args = argv[1:]

    if args and args[0] == "--subtract":
        operands = args[1:]
        if len(operands) != 2:
            sys.stderr.write("error: --subtract requires exactly two integer arguments\n")
            return 1
        try:
            a = int(operands[0])
            b = int(operands[1])
        except ValueError:
            sys.stderr.write("error: both arguments must be integers\n")
            return 1
        print(a - b)
        return 0

    if len(args) != 2:
        sys.stderr.write("error: exactly two integer arguments required\n")
        return 1
    try:
        a = int(args[0])
        b = int(args[1])
    except ValueError:
        sys.stderr.write("error: both arguments must be integers\n")
        return 1
    print(a + b)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
