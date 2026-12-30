"""Run the full regression suite independently of the browser fixture."""
import unittest


def run():
    suite = unittest.defaultTestLoader.discover("tests")
    total = suite.countTestCases()
    if not total:
        raise SystemExit("Empty test discovery")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun != total:
        raise SystemExit(
            f"Regression check failed: ran {result.testsRun}/{total}, "
            f"errors={len(result.errors)}, failures={len(result.failures)}, "
            f"skipped={len(result.skipped)}"
        )


if __name__ == "__main__":
    run()
