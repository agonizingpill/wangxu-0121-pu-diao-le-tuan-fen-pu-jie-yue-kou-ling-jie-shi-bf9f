"""Create an isolated persistent SQLite store for each business example."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from domain import accompaniments
from domain.seed import seed, samples
from runtime.storage import transaction


def register_accompaniments(conn, rehearsal_key='r-20261210', prefix='acc'):
    """Register a 440 Hz piano and a 442 Hz organ for one rehearsal."""
    for name, kind, hz in (('piano', 'piano', 440.0), ('organ', 'organ', 442.0)):
        reference = f'{prefix}-{name}'
        if accompaniments.current(conn, reference) is not None:
            continue
        accompaniments.apply(conn, {
            'ref': reference, 'rehearsal_key': rehearsal_key, 'kind': kind,
            'a4_hz': hz, 'rehearsals': rehearsal_key,
        }, 'operator')


class BusinessCase(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.path = Path(self.directory) / "test.sqlite3"
        self.conn = self.enterContext(transaction(self.path))
        seed(self.conn)
        self.payload = samples()[self.kind]
