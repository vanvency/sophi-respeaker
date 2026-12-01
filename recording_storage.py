"""Byte-bounded rolling archive for recordings created by the dashboard."""
from collections import deque


class RecordingArchive:
    def __init__(self, directory, limit):
        self.directory = directory
        self.limit = limit
        self.files = deque()
        self.bytes = 0
        self.evicted = 0

    def open(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        self.files = deque((path, path.stat().st_size) for path in sorted(self.directory.glob('chunk-*.wav')))
        self.bytes = sum(size for _, size in self.files)
        self.reserve(0)

    def reserve(self, size):
        if size > self.limit:
            return False
        while self.files and self.bytes + size > self.limit:
            path, previous_size = self.files[0]
            path.unlink(missing_ok=True)
            self.files.popleft()
            self.bytes -= previous_size
            self.evicted += 1
        return True

    def add(self, path):
        size = path.stat().st_size
        self.files.append((path, size))
        self.bytes += size

    def status(self):
        return {'bytes': self.bytes, 'limit': self.limit, 'files': len(self.files), 'evicted': self.evicted}
