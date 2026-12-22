"""Constrained home-directory navigation and freedesktop Trash with non-overwriting undo."""

import ctypes
import errno
import os
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from matrix.tools.contracts import Outcome, Result, ToolError

ROOTS = ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Videos")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


@dataclass(frozen=True, slots=True)
class Target:
    path: Path
    identity: tuple[int, int, int, int]

    @property
    def directory(self):
        return stat.S_ISDIR(self.identity[2])


@dataclass(frozen=True, slots=True)
class Trashed:
    original: Target
    name: str
    identity: tuple[int, int, int, int]


def identity(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_ctime_ns


def inspect(fd, name):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise ToolError("Only regular files and directories are supported.")
    return identity(info)


def rename_new(src_fd, src, dst_fd, dst):
    # Linux renameat2 makes the no-overwrite guarantee atomic.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise ToolError("Safe non-overwriting moves are unavailable.")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(src_fd, os.fsencode(src), dst_fd, os.fsencode(dst), 1):
        error = ctypes.get_errno()
        if error == errno.EXDEV:
            raise ToolError("This filesystem cannot use the home Trash safely.")
        if error == errno.EEXIST:
            raise ToolError("Destination already exists. Nothing was overwritten.")
        raise OSError(error, os.strerror(error))


class Files:
    def __init__(self, home=None, data_home=None):
        self.home = Path(home or Path.home()).resolve()
        data = Path(data_home or os.environ.get("XDG_DATA_HOME") or self.home / ".local/share")
        self.trash = data / "Trash"

    def canonical(self, value):
        raw = Path(value)
        if value.startswith("~/"):
            raw = self.home / value[2:]
        elif not raw.is_absolute():
            parts = raw.parts
            if not parts:
                raise ToolError("Choose an allowed location.")
            root = next((r for r in ROOTS if r.casefold() == parts[0].casefold()), None)
            if root is None:
                raise ToolError(
                    "Choose a path under Desktop, Documents, Downloads, Music, Pictures or Videos."
                )
            raw = self.home.joinpath(root, *parts[1:])
        try:
            parts = raw.relative_to(self.home).parts
        except ValueError:
            raise ToolError("Path is outside the allowed home locations.") from None
        if not parts or parts[0] not in ROOTS or any(p.startswith(".") for p in parts):
            raise ToolError("Path is outside the allowed home locations.")
        return self.home.joinpath(*parts)

    @contextmanager
    def parent(self, path):
        parts = path.relative_to(self.home).parts
        fd = os.open(self.home, DIRECTORY)
        try:
            for part in parts[:-1]:
                next_fd = os.open(part, DIRECTORY, dir_fd=fd)
                os.close(fd)
                fd = next_fd
            yield fd, parts[-1]
        finally:
            os.close(fd)

    def prepare(self, value, *, directory=False):
        path = self.canonical(value)
        try:
            with self.parent(path) as (fd, name):
                target = Target(path, inspect(fd, name))
        except OSError:
            raise ToolError("Path is missing, inaccessible, or contains a symbolic link.") from None
        if directory and not target.directory:
            raise ToolError("Choose a directory. Opening executable files is unavailable.")
        return target

    def check(self, target):
        if self.prepare(str(target.path)) != target:
            raise ToolError("The selected item changed. Request the action again.")

    def listing(self, target):
        with self.parent(target.path) as (parent, name):
            fd = os.open(name, DIRECTORY, dir_fd=parent)
            try:
                if identity(os.fstat(fd)) != target.identity:
                    raise ToolError("The selected directory changed. Request it again.")
                items = []
                with os.scandir(fd) as entries:
                    for entry in entries:
                        if entry.name.startswith("."):
                            continue
                        items.append(
                            entry.name if entry.name.isprintable() else "[unprintable name]"
                        )
                        if len(items) == 50:
                            break
            finally:
                os.close(fd)
        summary = "\n".join(sorted(items)) if items else "No visible entries."
        if len(items) == 50:
            summary += "\nShowing up to 50 entries."
        return Result(Outcome.SUCCEEDED, summary, "Directory entries observed.")

    @contextmanager
    def trash_folders(self):
        if not self.trash.is_absolute():
            raise ToolError("Trash location is invalid.")
        self.trash.mkdir(parents=True, mode=0o700, exist_ok=True)
        base = os.open(self.trash, DIRECTORY)
        descriptors = []
        try:
            for name in ("files", "info"):
                try:
                    os.mkdir(name, mode=0o700, dir_fd=base)
                except FileExistsError:
                    pass
                descriptors.append(os.open(name, DIRECTORY, dir_fd=base))
            for fd in (base, *descriptors):
                info = os.fstat(fd)
                if info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ToolError("Trash directories must be private to the signed-in user.")
            yield tuple(descriptors)
        finally:
            for fd in descriptors:
                os.close(fd)
            os.close(base)

    def move_to_trash(self, target):
        with self.parent(target.path) as (parent, source), self.trash_folders() as (files, info):
            if inspect(parent, source) != target.identity:
                raise ToolError("The selected item changed. Request the action again.")
            name = uuid4().hex + "-" + source[:80]
            metadata = name + ".trashinfo"
            data = (
                "[Trash Info]\nPath="
                + quote(str(target.path))
                + "\nDeletionDate="
                + datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
                + "\n"
            ).encode()
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            metadata_fd = os.open(metadata, flags, 0o600, dir_fd=info)
            try:
                with os.fdopen(metadata_fd, "wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                rename_new(parent, source, files, name)
            except BaseException:
                os.unlink(metadata, dir_fd=info)
                raise
            observed = inspect(files, name)
            if observed[:3] != target.identity[:3]:
                # A concurrent rename may have exchanged the source. Try safe rollback.
                try:
                    rename_new(files, name, parent, source)
                    os.unlink(metadata, dir_fd=info)
                except (OSError, ToolError):
                    return Result(
                        Outcome.UNVERIFIED,
                        "Trash target changed during the move. Inspect Trash.",
                        "Source identity mismatch.",
                    )
                raise ToolError("The selected item changed during the move. It was restored.")
            try:
                os.stat(source, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                return Result(
                    Outcome.SUCCEEDED,
                    f"Moved {target.path} to Trash. Say or type 'Undo last deletion' to restore.",
                    "Original path absent; matching item observed in Trash.",
                    Trashed(target, name, observed),
                )
            return Result(
                Outcome.UNVERIFIED,
                "Item reached Trash, but the original path now exists.",
                "Original path was recreated.",
            )

    def restore(self, token):
        target = token.original
        with (
            self.parent(target.path) as (parent, destination),
            self.trash_folders() as (files, info),
        ):
            if inspect(files, token.name) != token.identity:
                raise ToolError("The trashed item changed or is unavailable.")
            rename_new(files, token.name, parent, destination)
            restored = inspect(parent, destination)
            if restored[:3] != target.identity[:3]:
                return Result(
                    Outcome.UNVERIFIED,
                    "Restore could not be verified. Inspect the destination.",
                    "Destination identity mismatch.",
                )
            try:
                os.unlink(token.name + ".trashinfo", dir_fd=info)
            except OSError:
                return Result(
                    Outcome.UNVERIFIED,
                    "Item restored, but Trash metadata could not be removed.",
                    "Destination verified; metadata cleanup failed.",
                )
            return Result(
                Outcome.SUCCEEDED,
                f"Restored {target.path}.",
                "Matching item observed at original path.",
            )
