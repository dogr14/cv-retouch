"""Controller operations. A low-integrity task writes only its results."""
import retouch_job as jobs


def create(name):
    """Create a job. Returns the unique path under local/projects."""
    return jobs.create(name)


def open(folder):
    """Validate an exact job path, not a possibly ambiguous display name."""
    return jobs.project(folder)


def step(folder, name):
    """Allocate the next numbered round, returning its Path."""
    return jobs.step(folder, name)


def keep(folder, source, name=None):
    """Copy an approved file from work to final, never overwriting."""
    return jobs.keep(folder, source, name)
