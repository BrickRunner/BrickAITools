"""Narrow reference for fixture verification; not a concurrent cache."""


class VersionedCache:
    def __init__(self):
        self.values = {}
        self.versions = {}

    def invalidate(self, key):
        self.versions[key] = self.versions.get(key, 0) + 1
        self.values.pop(key, None)

    def get(self, key, fetch):
        if key in self.values:
            return self.values[key]
        for _ in range(3):
            generation = self.versions.get(key, 0)
            value = fetch()
            if self.versions.get(key, 0) == generation:
                self.values[key] = value
                return value
        raise RuntimeError("cache key changed during three fetches")
