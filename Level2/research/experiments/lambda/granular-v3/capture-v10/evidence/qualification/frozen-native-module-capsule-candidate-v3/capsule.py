"""Test entrypoint for exact proposed installed module bodies."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/"python"))
sys.path.insert(0,str(Path(__file__).resolve().parent/"candidate/python"))
from frozen_native_capsule import *
