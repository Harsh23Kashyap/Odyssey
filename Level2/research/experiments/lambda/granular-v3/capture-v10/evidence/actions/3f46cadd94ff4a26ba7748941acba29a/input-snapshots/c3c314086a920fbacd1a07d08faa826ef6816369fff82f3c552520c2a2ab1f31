"""Record a local engineering command before execution and retain stdout/stderr."""
import argparse
from pathlib import Path
import sys
from actions import run_action, subprocess_checked, render_journal

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--why',required=True)
    parser.add_argument('--sealed-reserve',action='store_true',help='Propagate sealed evidence scope before any command recording.')
    parser.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args(); command=args.command
    if command and command[0]=='--':command=command[1:]
    if not command:parser.error('command is required')
    root=Path(__file__).resolve().parents[1]
    try:
        receipt=run_action(root,'engineering-command',command,
            lambda directory: (subprocess_checked(command,root,directory),{})[1],why=args.why,sealed_reserve=args.sealed_reserve)
        print(receipt['action_id'],receipt['status'])
    finally:render_journal(root)
if __name__=='__main__':main()
