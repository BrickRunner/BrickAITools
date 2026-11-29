"""A small cache with a known invalidation-during-load defect."""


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
        value = fetch()
        self.values[key] = value  # Bug: invalidate(key) may have run inside fetch().
        return value
