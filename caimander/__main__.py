import sys


def run(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["guard"]:  # a hook runs this on every prompt: leave the board and the ledger code unloaded
        from .guard.cli import main
        return main(argv[1:])
    if argv[:1] == ["hub"]:
        from .hub.cli import main
        return main(argv[1:])
    from .cli import main
    return main(argv)


if __name__ == "__main__":
    sys.exit(run())
