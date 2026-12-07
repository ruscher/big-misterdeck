"""The user's config.toml as the window edits it: comments and order kept (tomlkit),
validated by :func:`config.validate` before anything is written, replaced atomically.
"""

import os
import tempfile
import time
import tomllib

import tomlkit
from tomlkit.container import Container
from tomlkit.items import Table

from .. import config


class ChangedOutside(config.ConfigError):
    """The file changed since the window read it: writing would undo that change."""


class ConfigFile:
    def __init__(self, file=None):
        self.file = file or config.path()
        self.doc = None
        self.cfg = None              # validated, int keys: what the daemon would run
        self.known_at = None         # mtime of the file as last read or written, to tell an editor's change

    def load(self):
        """Read the file (or the commented example when there is none); ConfigError when it is broken."""
        # stat before reading: a change in between is then taken for a newer one, never missed
        known_at = self._mtime()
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
        self.doc, self.cfg = doc, self._checked(text)
        self.known_at = known_at

    def changed_outside(self):
        return self._mtime() != self.known_at

    def _mtime(self):
        try:
            return os.stat(self.file).st_mtime_ns
        except FileNotFoundError:
            return None

    def set_control(self, section, number, entry):
        """Replace one control (``entry`` None = back to its default); ConfigError leaves the file as it was.

        A control already in the file is edited where it is: tomlkit keeps the comments and blank
        lines after a table inside it, so replacing or removing the table would lose them.
        """
        doc = tomlkit.parse(self.doc.as_string())
        table = doc.setdefault(section, tomlkit.table(is_super_table=True))
        key = str(number)
        # "01" is button 1 to the service too, and the last spelling wins: editing "1" would change nothing
        for other in table:
            if other != key and other.strip().isdecimal() and int(other) == number:
                raise config.ConfigError(f'[{section}."{other}"] is control {number} written another way: '
                                         f'rename it to "{key}" in the file to change it here')
        current = table.get(key)
        if entry is None:
            if current is None:
                return
            entry = config.DEFAULTS[section].get(key) or {"action": "none"}
        if isinstance(current, Table):
            table[key] = _edited(current, entry)
        elif current is not None:          # an inline table: one line, no comments inside
            for name in [name for name in current if name not in entry]:
                del current[name]
            current.update(entry)
        else:
            item = tomlkit.table()
            item.update(entry)
            table[key] = item
        self._commit(doc)

    def set_values(self, section, values):
        doc = tomlkit.parse(self.doc.as_string())
        current = doc.get(section)
        if isinstance(current, Table):
            doc[section] = _edited(current, {**current.unwrap(), **values})
        else:
            doc.setdefault(section, tomlkit.table()).update(values)
        self._commit(doc)

    def create(self):
        """Write the commented example when there is no file yet, so an editor has something to open."""
        if self._mtime() is None:
            with open(config.EXAMPLE, encoding="utf-8") as handle:
                self._write(handle.read(), expected=None)

    def _commit(self, doc):
        if self.changed_outside():
            raise ChangedOutside(f"{self.file} changed since it was read")
        text = doc.as_string()
        cfg = self._checked(text)
        self._write(text, expected=self.known_at)
        self.doc, self.cfg = doc, cfg

    @staticmethod
    def _checked(text):
        # read back the way the service reads it, so what passes here is what it runs
        try:
            return config.over_defaults(tomllib.loads(text))
        except tomllib.TOMLDecodeError as error:
            raise config.ConfigError(str(error)) from error

    def _write(self, text, expected):
        """Replace the file with ``text`` unless its mtime is no longer ``expected`` (None: no file)."""
        target = os.path.realpath(self.file)   # a symlinked file (a dotfiles folder) stays a link
        folder = os.path.dirname(target)
        os.makedirs(folder, exist_ok=True)
        try:
            mode = os.stat(target).st_mode & 0o777
        except FileNotFoundError:
            mode = 0o644
        fd, temp = tempfile.mkstemp(dir=folder, prefix=".config.toml.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.chmod(temp, mode)
            # the rename keeps the temporary file's mtime: known before the file is published, an
            # editor's write right after it still counts as a change
            written_at = os.stat(temp).st_mtime_ns
            # checked again at the last moment: validating and writing took time an editor could save in
            if self._mtime() != expected:
                raise ChangedOutside(f"{self.file} changed while it was being written")
            os.replace(temp, target)
        except BaseException:
            os.unlink(temp)
            raise
        self.known_at = written_at

    def set_aside(self):
        """Rename a broken file next to itself and start from the defaults; returns the copy's path."""
        copy = f"{self.file}.broken-{time.strftime('%Y%m%d-%H%M%S')}"
        os.rename(self.file, copy)
        self.load()
        return copy


def _edited(old, entry):
    """``old`` with ``entry``'s keys: its comments, blank lines and each kept key's own comment stay
    where they were, and keys it did not have follow its last key."""
    new = Table(Container(), old.trivia, is_aot_element=False)
    body = list(old.value.body)
    last = max((i for i, (key, _) in enumerate(body) if key is not None), default=-1)
    added = {name: value for name, value in entry.items() if name not in old}
    if last < 0:
        new.update(added)
    for i, (key, item) in enumerate(body):
        if key is None:
            new.add(item)
        elif key.key in entry:
            old[key.key] = entry[key.key]       # an assignment keeps the line's comment
            new.add(key, old.item(key.key))
        if i == last:
            new.update(added)
    return new
