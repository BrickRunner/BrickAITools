"""Deterministic regression checks for cache invalidation."""
import unittest
from cache import VersionedCache


class CacheContract(unittest.TestCase):
    def test_basic_hit_and_invalidate(self):
        cache = VersionedCache()
        calls = []
        def fetch():
            calls.append(len(calls))
            return calls[-1]
        self.assertEqual(cache.get("a", fetch), 0)
        self.assertEqual(cache.get("a", fetch), 0)
        self.assertEqual(len(calls), 1)
        cache.invalidate("a")
        self.assertEqual(cache.get("a", fetch), 1)
        self.assertEqual(len(calls), 2)

    def test_invalidate_during_fetch_discards_stale_value(self):
        cache = VersionedCache()
        calls = []
        def fetch():
            calls.append(len(calls))
            if len(calls) == 1:
                cache.invalidate("a")
                return "old"
            return "new"
        self.assertEqual(cache.get("a", fetch), "new")
        self.assertEqual(cache.get("a", fetch), "new")
        self.assertEqual(len(calls), 2)

    def test_other_key_and_fetch_failure(self):
        cache = VersionedCache()
        calls = []
        def fetch():
            calls.append(1)
            cache.invalidate("b")
            return "stable"
        self.assertEqual(cache.get("a", fetch), "stable")
        self.assertEqual(len(calls), 1)
        def fails():
            raise ValueError("source unavailable")
        with self.assertRaises(ValueError):
            cache.get("c", fails)
        self.assertNotIn("c", cache.values)


if __name__ == "__main__":
    unittest.main()
