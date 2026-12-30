"""The row with a host's note."""
from __future__ import annotations

from ..includes import Row
from ..model import Block, Document
from ..notes import get_note, other_comments, set_note
from ..screen import cells, clean, fit
from ..text import *
from .core import LABEL, NOTE_ROWS, Change, Core, Text, wrap


class NotePart(Core):
    """A part of App, see core.py."""

    # the note

    def note_row(self, doc: Document, block: Block, index: int | None,
                 alias: str | None) -> tuple[str, str, str, str, Change, Change]:
        """What the form's row() takes: label, value, caption, help, and what Enter and x do.

        alias is the host in the form.
        """
        text, more = " ".join(get_note(doc, block)), other_comments(doc, block)
        help = NOTE_HELP
        wide = self.scr.getmaxyx()[1] - 3
        if cells(clean(text)) > wide - LABEL - 4:  # the row cuts it off, so read it down here
            help = text if cells(clean(text)) <= 4 * wide else fit(text, 4 * wide - 10) + "..."
        elif more:
            help += OTHER_COMMENT_HERE_LOOK.format(more=more, s='s' * (more > 1), it_isn_they_aren=IT_ISN if more == 1 else THEY_AREN)
        return (NOTE, text, NOTE_COMMENT_IN_FILE, help, lambda: self.edit_note(index, alias),
                lambda: self.clear_note(index, alias))

    def write_note(self, index: int | None, text: str, alias: str | None) -> bool:
        """Set the note, empty text removes it. False if that got taken back.

        self.note says why then, and is empty if they chose to.
        """
        return self.apply(lambda: set_note(self.doc, self.block(self.doc, index), text), alias,
                          self.on(THE_NOTE, index, alias))

    def edit_note(self, index: int | None, alias: str | None) -> None:
        """Ask for the note as one line. Asks again if the text won't do, an empty one removes it."""
        text: str | None
        text = " ".join(get_note(self.doc, self.block(self.doc, index)))
        while True:
            text = self.prompt(NOTE, text, NOTE_COMMENT_IN_FILE, NOTE_HELP)
            if text is None:
                return
            if not text:
                self.clear_note(index, alias)
                return
            if self.write_note(index, text, alias) or not self.note:
                return

    def clear_note(self, index: int | None, alias: str | None) -> None:
        """Remove the note. The next comment on the host can turn into the note then, so say so."""
        if not get_note(self.doc, self.block(self.doc, index)):
            self.message(THERES_NO_NOTE)
        elif self.write_note(index, "", alias) and not self.note:
            more = get_note(self.doc, self.block(self.doc, index))
            self.message(NOTE_REMOVED_U_BRINGS.format(this_is_another_=THIS_IS_ANOTHER_COMMENT * bool(more)),
                         good=True)

    def note_preview(self, row: Row) -> list[Text]:
        """The note as the host list shows it, cut to NOTE_ROWS lines."""
        lines = [part for text in row.note[:NOTE_ROWS + 1] for part in wrap(text, self.scr.getmaxyx()[1] - 5)]
        if len(lines) > NOTE_ROWS:
            lines[NOTE_ROWS - 1:] = [fit(lines[NOTE_ROWS - 1], self.scr.getmaxyx()[1] - 9).rstrip() + " ..."]
        return [[("# ", self.dim), (line, 0)] for line in lines]
