
import argparse

from ettle.cli import build_parser


def test_every_argument_and_subcommand_has_help():
    missing = []

    def walk(parser, path):
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    walk(child, f"{path} {name}")

                for name, choice in zip(action.choices, action._choices_actions, strict=False):
                    if not choice.help or not choice.help.strip():
                        missing.append(f"{path}: subcommand {name}")

            elif not action.help or not action.help.strip():
                missing.append(f"{path}: argument {action.dest}")

    walk(build_parser(), "ettle")

    assert not missing, "Missing help text:\n" + "\n".join(missing)
