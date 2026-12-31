#!/usr/bin/env python3
# Copyright (c) 2026 Jacob P. MIT License, https://github.com/jpapenfuss/sshcfg/blob/main/LICENSE
"""Manage ~/.ssh/config from the terminal."""
from __future__ import annotations

import argparse
import base64
import binascii
import codecs
import curses
import difflib
import errno
import fcntl
import fnmatch
import getpass
import glob
import hashlib
import json
import locale
import os
import pwd
import re
import select
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import termios
import textwrap
import threading
import time
import tty
import unicodedata
from bisect import bisect_left
from collections import Counter
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache, partial
from itertools import chain, count, permutations, takewhile
from typing import Any, Callable, Container, Dict, Hashable, Iterable, Iterator, List, Literal, Mapping, NamedTuple, Optional, Sequence, Tuple, Union

VERSION = "0.2.1"
