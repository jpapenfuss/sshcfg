"""The whole App. Not in the script, build.py makes one class out of its pieces there."""
from __future__ import annotations

from .adding import AddingPart
from .algorithms import AlgorithmsPart
from .backups import BackupsPart
from .changes import ChangesPart
from .core import Core
from .effective import EffectivePart
from .failure import FailurePart
from .form import FormPart
from .forwards import ForwardsPart
from .hints import HintsPart
from .hostlist import HostListPart
from .install import InstallPart
from .keyscreen import KeyScreenPart
from .marked import MarkedPart
from .moving import MovingPart
from .newkey import NewKeyPart
from .note import NotePart
from .options import OptionsPart
from .outside import OutsidePart
from .problems import ProblemsPart
from .sharing import SharingPart
from .testing import TestingPart
from .ways import WaysPart
from .widgets import WidgetsPart


class App(WidgetsPart, HintsPart, ChangesPart, OutsidePart, AddingPart, MovingPart, BackupsPart, MarkedPart,
          SharingPart, FormPart, NewKeyPart, ForwardsPart, OptionsPart, AlgorithmsPart, NotePart, EffectivePart,
          KeyScreenPart, ProblemsPart, FailurePart, HostListPart, InstallPart, TestingPart, WaysPart, Core):
    """The whole interface, see Core."""
