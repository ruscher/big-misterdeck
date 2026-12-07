"""The user's config.toml as the window edits it: comments and order kept (tomlkit),
validated by :func:`config.validate` before anything is written, replaced atomically.
"""

import os
import tempfile
import time

import tomlkit
from tomlkit.items import InlineTable

from .. import config


class ConfigFile:
    def __init__(self, file=None):
        self.file = file or config.path()
        self.doc = None
        self.cfg = None              # validated, int keys: what the daemon would run
        self.written_at = None       # mtime of our last write, to tell our own change from an editor's

    def load(self):
        """Read the file (or the commented example when there is none); ConfigError when it is broken."""
        try:
            with open(self.file, encoding="utf-8") as handle:
                text = handle.read()
        except FileNotFoundError:
            with open(config.EXAMPLE, encoding="utf-8") as handle:
                text = handle.read()
        try:
            doc = tomlkit.parse(text)
        except tomlkit.exceptions.ParseError as error:
            raise config.ConfigError(f"{self.file}: {error}") from error
        cfg = config.validate(config._merge(config.DEFAULTS, doc.unwrap()))
        self.doc, self.cfg = doc, cfg

    def changed_outside(self):
        try:
            return os.stat(self.file).st_mtime_ns != self.written_at
        except FileNotFoundError:
            return self.written_at is not None

    def set_control(self, section, number, entry):
        """Replace one control (``entry`` None = back to its default); ConfigError leaves the file as it was."""
        doc = tomlkit.parse(self.doc.as_string())
        table = doc.setdefault(section, tomlkit.table(is_super_table=True))
        key = str(number)
        if entry is None:
            table.pop(key, None)
        else:
            # replaced, never removed and added: that moves the control to the end of its section
            # and leaves one more blank line where it was on every save
            item = tomlkit.inline_table() if isinstance(table.get(key), InlineTable) else tomlkit.table()
            item.update(entry)
            table[key] = item
        self._commit(doc)

    def set_values(self, section, values):
        doc = tomlkit.parse(self.doc.as_string())
        table = doc.setdefault(section, tomlkit.table())
        table.update(values)
        self._commit(doc)

    def _commit(self, doc):
        cfg = config.validate(config._merge(config.DEFAULTS, doc.unwrap()))
        self._write(doc.as_string())
        self.doc, self.cfg = doc, cfg

    def _write(self, text):
        folder = os.path.dirname(self.file)
        os.makedirs(folder, exist_ok=True)
        try:
            mode = os.stat(self.file).st_mode & 0o777
        except FileNotFoundError:
            mode = 0o644
        fd, temp = tempfile.mkstemp(dir=folder, prefix=".config.toml.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.chmod(temp, mode)
            os.replace(temp, self.file)
        except BaseException:
            os.unlink(temp)
            raise
        self.written_at = os.stat(self.file).st_mtime_ns

    def set_aside(self):
        """Rename a broken file next to itself and start from the defaults; returns the copy's path."""
        copy = f"{self.file}.broken-{time.strftime('%Y%m%d-%H%M%S')}"
        os.rename(self.file, copy)
        self.load()
        return copy

